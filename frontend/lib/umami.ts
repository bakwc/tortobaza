type UmamiEventData = Record<string, string | number | boolean>;

declare global {
  interface Window {
    umami: {
      track: (event: string, data?: UmamiEventData) => void;
    };
  }
}

export function track(name: string, data: UmamiEventData): void {
  window.umami.track(name, data);
}
