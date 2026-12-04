/** Bridge to the pywebview window injected by server/run.py. */
export type WindowControls = {
  minimize: () => void | Promise<void>
  maximize: () => void | Promise<void>
  restore: () => void | Promise<void>
  close: () => void | Promise<void>
}

declare global {
  interface Window {
    pywebview?: {
      api?: WindowControls
    }
  }
}

export function windowControls(): WindowControls | null {
  if (typeof window === 'undefined') return null
  return window.pywebview?.api ?? null
}
