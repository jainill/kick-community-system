// Uses only the project's installed React and TypeScript. No network, backend or database.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {createRequire}=require('node:module');
const root=path.resolve(__dirname,'../..');
const localRequire=createRequire(path.join(root,'dashboard/package.json'));
const ts=localRequire('typescript');
const React=localRequire('react');
const {renderToStaticMarkup}=localRequire('react-dom/server');
const source=fs.readFileSync(path.join(root,'dashboard/src/components/UiControls.tsx'),'utf8');
const compiled=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const mod={exports:{}};
new Function('require','module','exports',compiled)(localRequire,mod,mod.exports);
const {ThemedSelect,ResponsiveTable}=mod.exports;
const h=React.createElement;
function find(node,predicate){if(Array.isArray(node))return node.flatMap(x=>find(x,predicate));if(!React.isValidElement(node))return [];return [...(predicate(node)?[node]:[]),...find(node.props.children,predicate)];}
test('select retains option, value, disabled and event contracts',()=>{
 const changed=()=>{};const options=[h('option',{key:'a',value:'a'},'A'),h('option',{key:'b',value:'b',disabled:true},'B')];
 const result=ThemedSelect({className:'existing',value:'a',onChange:changed,disabled:true,name:'channel',children:options,'aria-label':'Channel'});
 assert.equal(result.type,'select');assert.equal(result.props.onChange,changed);assert.equal(result.props.value,'a');assert.equal(result.props.disabled,true);assert.equal(result.props.children,options);assert.match(result.props.className,/existing sv-select/);
 const html=renderToStaticMarkup(result);assert.match(html,/name="channel"/);assert.match(html,/selected=""/);assert.match(html,/aria-label="Channel"/);
});
test('dynamic columns, keyed fragments, colspan and original button handlers survive',()=>{
 const fulfill=()=>{};const refund=()=>{};const headings=['Member','Points','Actions'];
 const row=h('tr',{key:'member'},h('td',null,'A very long member username that must stay accessible'),h('td',null,123456789),h('td',null,h('div',{className:'table-actions'},h('button',{onClick:fulfill,disabled:true,className:'action-button'},'Fulfill'),h('button',{onClick:refund,className:'danger-button'},'Refund'))));
 const extra=h('tr',{key:'edit'},h('td',{colSpan:3},h('input',{defaultValue:'keep this'})));
 const table=ResponsiveTable({className:'streamer-table',children:[h('thead',{key:'h'},h('tr',null,headings.map(x=>h('th',{key:x},x)))),h('tbody',{key:'b'},h(React.Fragment,{key:'pair'},row,extra))]});
 const btn=find(table,e=>e.type==='button');assert.equal(btn.length,2);assert.equal(btn[0].props.onClick,fulfill);assert.equal(btn[1].props.onClick,refund);assert.equal(btn[0].props.disabled,true);
 const cells=find(table,e=>e.type==='td');assert.equal(cells.length,4);assert.equal(cells[3].props.colSpan,3);assert.match(cells[2].props.className,/sv-action-cell/);
 const html=renderToStaticMarkup(table);assert.match(html,/A very long member username that must stay accessible/);assert.match(html,/123456789/);assert.match(html,/sv-cell-label/);assert.match(html,/keep this/);assert.match(html,/colSpan="3"/i);assert.equal(find(table,e=>e.type==='th').length,3);
});
test('audit action text is not classified as an action control',()=>{
 const table=ResponsiveTable({children:[h('thead',{key:'h'},h('tr',null,h('th',null,'Action'))),h('tbody',{key:'b'},h('tr',null,h('td',null,'Updated settings')))]});assert.doesNotMatch(find(table,e=>e.type==='td')[0].props.className,/sv-action-cell/);
});
