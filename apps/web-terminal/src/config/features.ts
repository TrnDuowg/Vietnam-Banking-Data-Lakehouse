/**
 * Feature toggles for Portal 1 (`web-terminal`).
 *
 * Graph Explorer (`/graph`, SPEC_25) is scoped to ĐATN and hidden from the
 * Đồ án 2 web deployment unless `VITE_ENABLE_GRAPH=true` is explicitly set.
 */
export const ENABLE_GRAPH_EXPLORER: boolean = import.meta.env.VITE_ENABLE_GRAPH === 'true'
