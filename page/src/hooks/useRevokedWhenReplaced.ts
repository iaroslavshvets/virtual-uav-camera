import {useEffect} from 'react';

export function useRevokedWhenReplaced(pictureAddress: string | null): void {
  useEffect(
    () => () => {
      if (pictureAddress !== null) {
        URL.revokeObjectURL(pictureAddress);
      }
    },
    [pictureAddress],
  );
}
