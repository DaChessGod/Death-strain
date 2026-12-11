// Claude-written. One place to pin the Pyodide version the site loads from the CDN.
// Bump deliberately: numpy versions (and float results) can change between releases.
export const PYODIDE_VERSION = "314.0.8"; // Python 3.14.2, numpy 2.4.6
export const PYODIDE_INDEX_URL = `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`;
