import '@testing-library/jest-dom/vitest';
import {cleanup} from '@testing-library/react';
import {afterEach} from 'vitest';

afterEach(cleanup);

window.matchMedia = (query: string) =>
  ({
    matches: false,
    media: query,
    onchange: null,
    addListener() {},
    removeListener() {},
    addEventListener() {},
    removeEventListener() {},
    dispatchEvent: () => false,
  }) as MediaQueryList;

globalThis.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};

let picturesShown = 0;
URL.createObjectURL = () => {
  picturesShown += 1;
  return `blob:picture-${picturesShown}`;
};
URL.revokeObjectURL = () => {};

const aPaintThatDrawsNothing = new Proxy(
  {},
  {get: () => () => {}},
) as CanvasRenderingContext2D;
HTMLCanvasElement.prototype.getContext = (() =>
  aPaintThatDrawsNothing) as unknown as HTMLCanvasElement['getContext'];
