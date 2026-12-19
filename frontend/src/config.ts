const params = new URLSearchParams(window.location.search)

/** `?mock` runs the whole frontend against files in public/mock and a scripted stream. */
export const IS_MOCK = params.has('mock')
/** `?debug` (or mock mode) shows the developer panel. */
export const SHOW_DEBUG = params.has('debug') || IS_MOCK
/** `?doc=<id>` opens a real document from the backend. */
export const DOC_ID: string | null = IS_MOCK ? 'mock-doc' : params.get('doc')
