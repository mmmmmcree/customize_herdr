// Icons shipped in icons/. Git paths are repo-relative and use / on every OS.
const extensions = new Map();
for (const [icon, names] of Object.entries({
  c: "c", cpp: "cc cpp cxx c++ cu ixx cppm inl ipp tpp", h: "h", hpp: "hpp hh hxx h++ cuh",
  csharp: "cs csx", cmake: "cmake", shader: "ush usf shader shadergraph shadervariants hlsl hlsli fx fxh cg cginc glsl glslinc wgsl metal compute vert frag geom tesc tese comp vs fs gs vsh fsh rgen rchit rmiss",
  javascript: "js cjs mjs", typescript: "ts mts cts", react: "jsx", react_ts: "tsx",
  python: "py pyi pyw pyx", rust: "rs", ruby: "rb rake", swift: "swift", dart: "dart",
  go: "go", java: "java", kotlin: "kt kts", php: "php", lua: "lua", vue: "vue",
  powershell: "ps1 psm1 psd1", unity: "unity prefab asmdef", godot: "gd godot tscn tres",
  json: "json jsonc json5 jsonl uproject uplugin code-workspace version-control-workspace",
  html: "html htm", css: "css", sass: "sass scss", xml: "xml xaml csproj vcxproj props targets",
  markdown: "md mdx markdown", toml: "toml", yaml: "yaml yml", docker: "dockerfile",
  git: "gitignore gitmodules gitattributes gitconfig gitkeep", key: "key pem pfx crt",
  document: "txt text ini cfg conf csv log rst uprojectdirs", pdf: "pdf",
  database: "sql db sqlite sqlite3", font: "otf ttf woff woff2",
  image: "png jpg jpeg gif svg ico bmp tga webp avif psd tiff tif exr hdr dds",
  zip: "zip 7z rar tar gz tgz xz bz2",
})) {
  for (const suffix of names.split(" ")) extensions.set(suffix, icon);
}

export function iconFor(path) {
  const name = path.split(/[\\/]/).pop().toLowerCase();
  if (name === "cmakelists.txt") return "cmake";
  if (/^(dockerfile|docker-compose|compose)(\.|$)/.test(name)) return "docker";
  if (/^(readme|license|changelog|authors|notice)$/.test(name)) return "document";
  return name.includes(".") ? extensions.get(name.slice(name.lastIndexOf(".") + 1)) ?? "file" : "file";
}

function accumulate(target, file) {
  if (Number.isFinite(file.add)) target.add += file.add;
  if (Number.isFinite(file.del)) target.del += file.del;
  return target;
}

export function totals(files) {
  return files.reduce(accumulate, { add: 0, del: 0 });
}

function byName(a, b) {
  return a.name.toLowerCase().localeCompare(b.name.toLowerCase()) || a.name.localeCompare(b.name);
}

export function entries(files, tree, folded = () => false) {
  if (!tree) {
    return files.map(file => {
      const path = file.path.replace(/\\/g, "/");
      const index = path.lastIndexOf("/");
      return { file, name: path.slice(index + 1), dir: index < 0 ? "" : path.slice(0, index), depth: 0 };
    }).sort((a, b) => a.file.path.localeCompare(b.file.path));
  }

  // Build once per group. Totals include rows currently hidden by a fold.
  const root = { folders: new Map(), files: [] };
  for (const file of files) {
    const parts = file.path.split(/[\\/]/);
    const basename = parts.pop();
    let parent = root, folder = "";
    for (const [depth, name] of parts.entries()) {
      folder += name + "/";
      if (!parent.folders.has(name)) {
        parent.folders.set(name, { name, folder, depth, add: 0, del: 0, folders: new Map(), files: [] });
      }
      parent = parent.folders.get(name);
      accumulate(parent, file);
    }
    parent.files.push({ file, name: basename, dir: "", depth: parts.length });
  }
  const rows = [];
  function visit(parent) {
    for (const node of [...parent.folders.values()].sort(byName)) {
      const { folder, name, depth, add, del } = node;
      rows.push({ folder, name, depth, add, del });
      if (!folded(folder)) visit(node);
    }
    for (const file of parent.files.sort(byName)) rows.push(file);
  }
  visit(root);
  return rows;
}

export function findNode(node, id) {
  if (!node) return;
  if (node.id === id) return node;
  for (const child of node.children ?? []) {
    const match = findNode(child, id);
    if (match) return match;
  }
}

export function locationKey(space, focus) {
  const cwd = space?.machine ? "" : (focus?.cwd || space?.folder || "");
  return { cwd, key: JSON.stringify([space?.id, space?.machine, cwd]) };
}
