import type {RefObject} from 'react';
import {useEffect, useState} from 'react';

export function useWidthOf(element: RefObject<HTMLElement | null>): number {
  const [width, setWidth] = useState(0);

  useEffect(() => {
    const measured = element.current;
    if (measured === null) {
      return;
    }
    const watching = new ResizeObserver(() => setWidth(measured.clientWidth));
    watching.observe(measured);
    setWidth(measured.clientWidth);
    return () => watching.disconnect();
  }, [element]);

  return width;
}
