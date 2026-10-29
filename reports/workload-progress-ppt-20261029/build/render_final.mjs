import fs from 'node:fs/promises';
import {FileBlob,PresentationFile} from 'file:///C:/Users/feiya/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs';
const root='C:/pim_gemv/reports/workload-progress-ppt-20261029';
const p=await PresentationFile.importPptx(await FileBlob.load(root+'/output/PIM地址翻译_工作负载选择与实验进展_20261029.pptx'));
await fs.mkdir(root+'/build/final-rendered',{recursive:true});
for(const [i,s] of p.slides.items.entries()){
 const b=await p.export({slide:s,format:'png',scale:1});
 await fs.writeFile(root+`/build/final-rendered/slide-${i+1}.png`,new Uint8Array(await b.arrayBuffer()));
}
await fs.writeFile(root+'/build/final-inspection.ndjson',(await p.inspect({kind:'slide,textbox,table,chart,notes',maxChars:180000})).ndjson);
console.log(JSON.stringify({slides:p.slides.items.length,rendered:p.slides.items.length,complete:true}));
process.exit(0);
