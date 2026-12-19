import { css } from "@codemirror/lang-css";
import { html } from "@codemirror/lang-html";
import { javascript } from "@codemirror/lang-javascript";
import { json } from "@codemirror/lang-json";
import { markdown } from "@codemirror/lang-markdown";
import { php } from "@codemirror/lang-php";
import { python } from "@codemirror/lang-python";
import { rust } from "@codemirror/lang-rust";
import { sql } from "@codemirror/lang-sql";
import { xml } from "@codemirror/lang-xml";
import { yaml } from "@codemirror/lang-yaml";
import { StreamLanguage } from "@codemirror/language";
import { dockerFile } from "@codemirror/legacy-modes/mode/dockerfile";
import { nginx } from "@codemirror/legacy-modes/mode/nginx";
import { properties } from "@codemirror/legacy-modes/mode/properties";
import { shell } from "@codemirror/legacy-modes/mode/shell";
import { toml } from "@codemirror/legacy-modes/mode/toml";

const stream = (mode) => () => StreamLanguage.define(mode);

const BY_EXTENSION = {
  js: () => javascript(), mjs: () => javascript(), cjs: () => javascript(), jsx: () => javascript({ jsx: true }),
  ts: () => javascript({ typescript: true }), tsx: () => javascript({ typescript: true, jsx: true }),
  py: python, json, html, htm: html, css, md: markdown, yml: yaml, yaml, xml, svg: xml, php, rs: rust, sql,
  sh: stream(shell), bash: stream(shell), env: stream(properties), ini: stream(properties), conf: stream(nginx),
  service: stream(properties), properties: stream(properties), toml: stream(toml),
};

export function languageFor(path) {
  const name = path.split("/").pop().toLowerCase();
  if (name === "dockerfile") return StreamLanguage.define(dockerFile);
  if (name.startsWith(".env")) return StreamLanguage.define(properties);
  if (name.includes("nginx") || path.includes("/sites-")) return StreamLanguage.define(nginx);
  return BY_EXTENSION[name.split(".").pop()]?.() ?? [];
}
