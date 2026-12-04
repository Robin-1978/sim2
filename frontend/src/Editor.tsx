import {useEffect, useRef, useState} from "react";
import {Client, requireStatus} from "./api";
import type {Json, ObjectData} from "./contracts";
import {caption, DataDetails, download, Notice, obj, text, useCommand} from "./ui";

interface Draft {
  template?: ObjectData;
  files?: Record<string, string>;
  artwork?: ObjectData;
  source?: string;
}
interface Result {
  status: string;
  message?: string;
  diagnostics?: (string | ObjectData)[];
  errors?: string[];
  warnings?: string[];
  template?: ObjectData;
  package_files?: Record<string, string>;
  package_assets?: ObjectData;
  source_path?: string;
  files?: unknown;
  artwork?: ObjectData;
  package?: string;
  world_id?: string;
  description?: ObjectData;
}
const blank = () => ({world: {id: "new_world", name: "", premise: ""}, locations: [], agents: [], actions: [], behaviors: []});
export default function Editor({token}: {token: string}) {
  const [packages, setPackages] = useState<{path: string; id: string; name: string}[]>([]);
  const [draft, setDraft] = useState<Draft>({template: blank()});
  const [source, setSource] = useState(JSON.stringify(blank(), null, 2));
  const [file, setFile] = useState("");
  const [format, setFormat] = useState<"source" | "form">("source");
  const [modified, setModified] = useState(false);
  const [result, setResult] = useState<Result | null>(null);
  const [revision, setRevision] = useState(0);
  const [brief, setBrief] = useState("");
  const [output, setOutput] = useState("");
  const [instance, setInstance] = useState("");
  const [schema, setSchema] = useState<ObjectData | null>(null);
  const [catalogError, setCatalogError] = useState("");
  const command = useCommand();
  const currentRevision = useRef(0);
  useEffect(() => {
    const scope = new AbortController();
    const client = new Client(token, scope.signal);
    void client.get<{packages: typeof packages}>("/authoring/catalog")
      .then(value => {if (!scope.signal.aborted) setPackages(value.packages || []);})
      .catch(error => {if (!scope.signal.aborted) setCatalogError(error.message);});
    void client.get<{schema: ObjectData}>("/authoring/schema")
      .then(value => {if (!scope.signal.aborted) setSchema(value.schema);})
      .catch(() => {});
    return () => scope.abort();
  }, [token]);
  useEffect(() => {
    if (!modified) return;
    const warn = (event: BeforeUnloadEvent) => {event.preventDefault();};
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [modified]);

  function advance() {
    const revision = ++currentRevision.current;
    setRevision(revision);
    setResult(null);
  }
  function update(next: Draft) {
    advance();
    setDraft(next);
    setModified(true);
  }
  function load(next: Draft, dirty: boolean) {
    advance();
    setDraft(next);
    setModified(dirty);
    setSource(JSON.stringify(next.template || blank(), null, 2));
    setFile(Object.keys(next.files || {})[0] || "");
    setOutput("");
    setFormat("source");
  }
  function mayReplace() {return !modified || window.confirm("替换当前未保存的草稿？");}
  function open(path: string) {
    if (!path || !mayReplace()) return;
    void command.run(async () => {
      const response = requireStatus(await new Client(token).post<Result>("/authoring/open", {path}), "passed");
      load({
        template: response.template,
        files: Object.keys(response.package_files || {}).length ? response.package_files : undefined,
        artwork: {...obj(obj(response.template?.world).artwork), ...response.package_assets},
        source: response.source_path,
      }, false);
      setResult(response);
    });
  }
  function compose() {
    if (draft.files) return {package_files: draft.files, artwork: draft.artwork};
    const parsed: Json = JSON.parse(source);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("草稿必须是一个 JSON 对象。");
    return parsed;
  }
  function check(kind: "compile" | "smoke" | "export" | "build-world", launch = false) {
    void command.run(async () => {
      const publishing = kind === "build-world";
      if (publishing && (!output.trim() || (launch && !instance.trim()))) throw new Error("填写输出目录和所需的实例 ID。");
      if (publishing && draft.source?.split("/").at(-1) === output.trim()) throw new Error("请选择新的输出目录，避免覆盖来源世界包。");
      const client = new Client(token);
      const submitted = currentRevision.current;
      const response = await client.post<Result>("/authoring/" + kind, {
        template: compose(), source_path: draft.source, draft_revision: submitted, minutes: 3,
        ...(publishing ? {output: output.trim(), instance_id: launch ? instance.trim() : undefined} : {}),
      });
      if (submitted === currentRevision.current) setResult(response);
      requireStatus(response, "passed");
      if (kind === "export") {
        download(new Blob([JSON.stringify({package_files: response.files, artwork: response.artwork ?? draft.artwork}, null, 2)], {type: "application/json"}), `${response.world_id || "world"}-package.json`);
      }
      if (publishing && submitted === currentRevision.current) setModified(false);
      if (launch) {
        requireStatus(await client.post<{status: string}>("/instances/activate", {instance_id: instance.trim()}), "accepted");
        location.assign("/v2/");
      }
    });
  }
  function sourceEdit(value: string) {
    if (draft.files) update({...draft, files: {...draft.files, [file]: value}});
    else {update(draft); setSource(value);}
  }
  const activeText = draft.files ? draft.files[file] || "" : source;
  const world = obj(draft.template?.world);
  return <section className="stack">
    <div className="row spread"><h1>世界编辑器</h1><span>草稿版本 {revision}{modified ? " · 未保存" : ""}</span></div>
    <div className="editor-layout">
      <aside className="panel stack editor-files">
        <label>打开世界包<select defaultValue="" onChange={event => {open(event.target.value); event.target.value = "";}} disabled={command.pending}>
          <option value="">选择世界包</option>{packages.map(item => <option key={item.path} value={item.path}>{item.name || item.id}</option>)}
        </select></label>
        {catalogError && <p>{catalogError}</p>}
        <button disabled={command.pending} onClick={() => {if (mayReplace()) load({template: blank()}, false);}}>新建空白模板</button>
        {schema && <DataDetails label="字段参考" value={schema}/>}
        {Object.keys(draft.files || {}).map(name => <button key={name} aria-pressed={file === name} onClick={() => setFile(name)}>{name}</button>)}
        <details><summary>从描述起草</summary><form className="stack" onSubmit={event => {
          event.preventDefault();
          if (mayReplace()) void command.run(async () => {
            const response = requireStatus(await new Client(token).post<Result>("/authoring/build", {brief}), "passed");
            load({template: response.template}, true);
          });
        }}><label>世界简述<textarea required value={brief} onChange={event => setBrief(event.target.value)}/></label>
          <button disabled={command.pending}>生成草稿</button></form></details>
      </aside>
      <div className="panel stack">
        <div className="row spread"><h2>{file || "世界模板"}</h2>
          {!draft.files && <button onClick={() => {
            if (format === "form") setFormat("source");
            else void command.run(async () => {
              setDraft({...draft, template: compose() as ObjectData});
              setFormat("form");
            });
          }}>{format === "source" ? "基本资料表单" : "源码"}</button>}</div>
        {format === "form" ? ["id", "name", "premise"].map(key =>
          <label key={key}>{({id: "世界 ID", name: "世界名称", premise: "世界设定"} as Record<string, string>)[key]}<input value={text(world[key])}
            onChange={event => {
              const template = {...draft.template, world: {...world, [key]: event.target.value}} as ObjectData;
              update({...draft, template}); setSource(JSON.stringify(template, null, 2));
            }}/></label>) : <textarea className="source-edit" aria-label="草稿源码" spellCheck={false} value={activeText} onChange={event => sourceEdit(event.target.value)}/>}
        <div className="row">
          <button disabled={command.pending} onClick={() => check("compile")}>编译检查</button>
          <button disabled={command.pending} onClick={() => check("smoke")}>试玩验证</button>
          <button disabled={command.pending} onClick={() => check("export")}>导出</button>
        </div>
      </div>
      <aside className="panel stack">
        <h2>诊断与发布</h2><Notice notice={command.notice}/>
        {result && <div className="stack" role="status"><b>{result.status === "passed" ? "检查通过" : "草稿需要修正"}</b>
          {(result.diagnostics?.length ? result.diagnostics : result.errors || []).map((item, index) =>
            <p key={index}>{typeof item === "string" ? item : [text(item.path), caption(item)].filter(Boolean).join(" · ")}</p>)}
          {result.warnings?.map(item => <p key={item}>{item}</p>)}
          {result.package && <p>已发布到 {result.package}</p>}
          {result.description && <DataDetails label="世界包检查详情" value={result.description}/>}</div>}
        <label>输出目录<input value={output} onChange={event => setOutput(event.target.value)} placeholder="my-world"/></label>
        <label>新实例 ID<input value={instance} onChange={event => setInstance(event.target.value)} placeholder="my-world-1"/></label>
        <button disabled={command.pending} onClick={() => check("build-world")}>发布世界包</button>
        <button disabled={command.pending} className="primary" onClick={() => check("build-world", true)}>发布并打开实例</button>
      </aside>
    </div>
  </section>;
}
