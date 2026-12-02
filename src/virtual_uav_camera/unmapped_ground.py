"""Unmapped ground: ground the world has no imagery of, which the mosaic leaves black, and
what a camera is shown there instead.

No one knows what lies there, so the picture carries on with a best guess: the colours of the
imagery nearest by, blurred the more the farther off that imagery is, until ground far from
any is the one colour all the imagery in sight averages to. So that the imagery does not end
at a line, its own texture carries on a short way past its end, as its reflection there,
fading evenly into the blur.
"""
from __future__ import annotations

from typing import cast

import numpy as np

from .arrays import Float32Array, FloatArray, IntArray, UInt8Array

BLACK = (0, 0, 0)
FULLY_COVERED = 255.0
HALF = 2
# Black this many pixels across, or wider, is ground without imagery; a narrower speck of
# black is a pixel of the imagery that happens to be black, and stays.
NARROWEST_UNMAPPED_GROUND_PX = 3
# The guess is as sharp, at each place, as a picture whose pixels are this share of the
# distance from there to the nearest imagery: the blur grows evenly with that distance.
GUESS_PIXEL_SHARE_OF_THE_DISTANCE_TO_IMAGERY = 1.0
NEXT_TO_THE_IMAGERY_PX = 0.5
DISTANCE_TRANSFORM_MASK_PX = 5
# The imagery's texture carries on this many mosaic pixels past its end, fading all the way.
TEXTURE_CARRIES_ON_FOR_PX = 64.0
# The imagery ends halfway between its last pixel's centre and the first one's without it.
PIXEL_CENTRE_TO_ITS_EDGE_PX = 0.5
NO_SLOPE = 1e-6
# The distance past the imagery's end climbs by one pixel a pixel straight away from it.
# Where two of its ends are equally near it climbs more slowly, the reflections of the two
# meet, and the texture gives way to the blur: fully from the lower slope, not at all from
# the higher.
SLOPE_WHERE_REFLECTIONS_MEET = 0.88
SLOPE_AWAY_FROM_ONE_END = 0.96
# OpenCV samples into pictures narrower than 32768 pixels; scattered samples are laid out in
# rows of this many.
SAMPLES_TO_A_ROW = 4096


def with_unmapped_ground_guessed(pixels: UInt8Array) -> UInt8Array:
    """``pixels`` of the mosaic with the black it leaves where it has no imagery filled in by
    the best guess. The imagery itself is as it was, its own black specks included; pixels
    with imagery everywhere, or with none at all, come back untouched."""
    import cv2

    black = cast(UInt8Array, cv2.inRange(
        pixels, np.array(BLACK, np.uint8), np.array(BLACK, np.uint8)))
    if cv2.countNonZero(black) == 0:
        return pixels
    unmapped = cast(UInt8Array, cv2.morphologyEx(
        black, cv2.MORPH_OPEN, cv2.getStructuringElement(
            cv2.MORPH_RECT, (NARROWEST_UNMAPPED_GROUND_PX, NARROWEST_UNMAPPED_GROUND_PX))))
    if cv2.countNonZero(unmapped) in (0, unmapped.size):
        return pixels
    height, width = unmapped.shape
    at_half_size = _half_of(width), _half_of(height)
    to_the_imagery_px = cast(Float32Array, cv2.distanceTransform(
        unmapped, cv2.DIST_L2, DISTANCE_TRANSFORM_MASK_PX))
    guess = _blurred_out_from_the_imagery(
        cv2.resize(pixels, at_half_size, interpolation=cv2.INTER_AREA).astype(np.float32),
        cv2.resize(cv2.bitwise_not(unmapped), at_half_size,
                   interpolation=cv2.INTER_AREA).astype(np.float32) / FULLY_COVERED,
        (cv2.resize(to_the_imagery_px, at_half_size, interpolation=cv2.INTER_AREA)
         / HALF).astype(np.float32))
    guessed = pixels.copy()
    np.copyto(
        guessed,
        cv2.resize(np.rint(guess).astype(np.uint8), (width, height),
                   interpolation=cv2.INTER_LINEAR),
        where=unmapped.astype(bool)[..., None])
    _carry_the_texture_on_past_the_imagery(guessed, pixels, unmapped, to_the_imagery_px)
    return guessed


def _carry_the_texture_on_past_the_imagery(
    guessed: UInt8Array,
    pixels: UInt8Array,
    unmapped: UInt8Array,
    to_the_imagery_px: Float32Array,
) -> None:
    """Give the unmapped pixels of ``guessed`` that lie near the imagery its texture: each
    shows the imagery as far inside its end as the pixel lies outside it, the less of it the
    farther out, and none where that reflection has no imagery either."""
    import cv2

    height, width = unmapped.shape
    found = np.nonzero((to_the_imagery_px > 0.0)
                       & (to_the_imagery_px <= TEXTURE_CARRIES_ON_FOR_PX))
    rows: IntArray = found[0]
    columns: IntArray = found[1]

    def past_the_end_px(rows_of_pixels: IntArray, columns_of_pixels: IntArray) -> Float32Array:
        """How far past the imagery's end pixels lie; the imagery's own last pixels lie as
        far inside it."""
        to_the_imagery = to_the_imagery_px[np.clip(rows_of_pixels, 0, height - 1),
                                           np.clip(columns_of_pixels, 0, width - 1)]
        return np.where(to_the_imagery > 0.0, to_the_imagery - PIXEL_CENTRE_TO_ITS_EDGE_PX,
                        -PIXEL_CENTRE_TO_ITS_EDGE_PX).astype(np.float32)

    away_across = (past_the_end_px(rows, columns + 1) - past_the_end_px(rows, columns - 1)) / 2.0
    away_down = (past_the_end_px(rows + 1, columns) - past_the_end_px(rows - 1, columns)) / 2.0
    slope = np.hypot(away_across, away_down)
    past_the_end = past_the_end_px(rows, columns)
    to_the_reflection_px = 2.0 * past_the_end / np.maximum(slope, NO_SLOPE)
    reflected_across = columns - to_the_reflection_px * away_across
    reflected_down = rows - to_the_reflection_px * away_down
    reflection = _sampled(pixels, reflected_across, reflected_down, cv2.BORDER_CONSTANT)
    reflection_has_imagery = 1.0 - _sampled(
        unmapped, reflected_across, reflected_down, cv2.BORDER_REPLICATE) / FULLY_COVERED
    texture_s_share = (
        (1.0 - _eased(past_the_end / TEXTURE_CARRIES_ON_FOR_PX))
        * _eased((slope - SLOPE_WHERE_REFLECTIONS_MEET)
                 / (SLOPE_AWAY_FROM_ONE_END - SLOPE_WHERE_REFLECTIONS_MEET))
        * (reflection_has_imagery == 1.0))
    blur = guessed[rows, columns].astype(np.float32)
    guessed[rows, columns] = np.rint(
        blur + (reflection - blur) * texture_s_share[:, None]).astype(np.uint8)


def _eased(share: FloatArray | Float32Array) -> FloatArray | Float32Array:
    """``share`` of the way from nothing to all, starting and ending gently."""
    within = np.clip(share, 0.0, 1.0)
    return within * within * (3.0 - 2.0 * within)


def _sampled(picture: Float32Array | UInt8Array, across: FloatArray, down: FloatArray,
             border: int) -> Float32Array:
    """``picture`` at scattered places ``across`` and ``down`` it, blended between its
    pixels: one value for each place, or one row of channels where it has channels."""
    import cv2

    places = across.size
    rows_of_samples = -(-places // SAMPLES_TO_A_ROW)
    laid_out = (rows_of_samples, SAMPLES_TO_A_ROW)

    def laid_out_in_rows(coordinates: FloatArray) -> Float32Array:
        padded = np.zeros(rows_of_samples * SAMPLES_TO_A_ROW, np.float32)
        padded[:places] = coordinates
        return padded.reshape(laid_out)

    samples = np.asarray(
        cv2.remap(picture, laid_out_in_rows(across), laid_out_in_rows(down),
                  interpolation=cv2.INTER_LINEAR, borderMode=border), dtype=np.float32)
    channels_of_a_sample = samples.shape[2:]
    return samples.reshape(-1, *channels_of_a_sample)[:places]


def _blurred_out_from_the_imagery(colour: Float32Array, covered: Float32Array,
                                  to_the_imagery_px: Float32Array,
                                  pixel_px: float = 1.0) -> Float32Array:
    """A picture with a colour everywhere, from one whose pixels hold the ``colour`` their
    imagery adds up to, the share of them it ``covered`` and how far each lies from the
    nearest imagery, ``to_the_imagery_px``, in pixels of the first picture, of which this
    one's are ``pixel_px`` across. A pixel near enough to the imagery for this picture's
    sharpness shows the colour of the imagery around it; one farther off takes its colour
    from the same picture blurred to half the size, and one in between a blend of the two."""
    import cv2

    height, width = covered.shape
    has_imagery = covered > 0.0
    own = np.divide(colour, covered[..., None], out=np.zeros_like(colour),
                    where=has_imagery[..., None])
    if height == 1 and width == 1:
        return own
    at_half_size = _half_of(width), _half_of(height)
    blurrier = cv2.resize(
        _blurred_out_from_the_imagery(
            cast(Float32Array, cv2.pyrDown(colour, dstsize=at_half_size)),
            cast(Float32Array, cv2.pyrDown(covered, dstsize=at_half_size)),
            cast(Float32Array, cv2.resize(to_the_imagery_px, at_half_size,
                                          interpolation=cv2.INTER_AREA)),
            pixel_px * HALF),
        (width, height), interpolation=cv2.INTER_LINEAR)
    sharp_enough_from_px = pixel_px / GUESS_PIXEL_SHARE_OF_THE_DISTANCE_TO_IMAGERY
    own_share = np.where(
        has_imagery,
        np.clip(1.0 - np.log2(np.maximum(to_the_imagery_px, NEXT_TO_THE_IMAGERY_PX)
                              / sharp_enough_from_px), 0.0, 1.0),
        0.0)[..., None]
    return cast(Float32Array, blurrier + (own - blurrier) * own_share)


def _half_of(side_px: int) -> int:
    return (side_px + 1) // HALF
