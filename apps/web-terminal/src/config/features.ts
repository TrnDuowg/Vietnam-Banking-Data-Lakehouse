/**
 * Feature toggles for Portal 1 (`web-terminal`).
 *
 * Graph Explorer (`/graph`, SPEC_25) is scoped to ĐATN and hidden from the
 * Đồ án 2 web deployment unless `VITE_ENABLE_GRAPH=true` is explicitly set.
 */
export const ENABLE_GRAPH_EXPLORER: boolean = import.meta.env.VITE_ENABLE_GRAPH === 'true'

export const PROJECT_GITHUB_URL = 'https://github.com/TrnDuowg/Vietnam-Banking-Data-Lakehouse'
export const FEEDBACK_FORM_URL: string = (
  import.meta.env.VITE_FEEDBACK_FORM_URL ||
  'https://docs.google.com/forms/d/e/1FAIpQLSdv-fUAkJ1OeFeZFtNbzPvZn1DV-vpMyY2XMGSW1VcFJjKTyg/viewform'
).trim()

export const AUTHOR_NAME = 'Trần Dương'
export const AUTHOR_HANDLE = '@TrnDuowg'
export const AUTHOR_CONTEXT = 'Đồ án II · Applied Math & CS'
export const AUTHOR_EMAIL = 'duongoce2005@gmail.com'
