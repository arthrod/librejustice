// Exercise the first operation performed by wasm-bindgen's browser initializer.
const fs = require('node:fs');
const wasm = new WebAssembly.Module(fs.readFileSync(process.argv[2]));
const imports = {};
for (const item of WebAssembly.Module.imports(wasm)) {
  if (item.kind !== 'function') {
    throw new Error('Unexpected hydration import: ' + item.name);
  }
  (imports[item.module] ??= {})[item.name] = () => 0;
}
const instance = new WebAssembly.Instance(wasm, imports);
instance.exports.__wbindgen_externrefs.grow(4);
