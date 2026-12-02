import {useEffect, useState} from 'react';

export function useOverview(address: string): HTMLImageElement | null {
  const [overview, setOverview] = useState<HTMLImageElement | null>(null);

  useEffect(() => {
    const picture = new Image();
    picture.addEventListener('load', () => setOverview(picture));
    picture.src = address;
    return () => {
      picture.src = '';
      setOverview(null);
    };
  }, [address]);

  return overview;
}
