import { readFile } from 'node:fs/promises';
import { dirname, basename } from 'node:path';
import { WASI } from 'node:wasi';

const [modulePath, configPath, auditPath] = process.argv.slice(2);
if (!modulePath || !configPath) throw new Error('usage: node run_wasi.mjs MODULE CONFIG [AUDIT]');
const args = [basename(modulePath), '/input/' + basename(configPath)];
const preopens = { '/input': dirname(configPath) };
if (auditPath) {
  args.push('/output/' + basename(auditPath));
  preopens['/output'] = dirname(auditPath);
}
const wasi = new WASI({ version: 'preview1', args, preopens, returnOnExit: true });
const module = await WebAssembly.compile(await readFile(modulePath));
const instance = await WebAssembly.instantiate(module, wasi.getImportObject());
process.exitCode = wasi.start(instance);
