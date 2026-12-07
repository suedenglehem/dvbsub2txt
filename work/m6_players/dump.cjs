const box = require("codem-isoboxer");
const fs = require("fs");
for (const f of ["dash_stld/init-stream2.m4s", "dash_stld/chunk-stream2-00001.m4s", "dash_stld/chunk-stream2-00002.m4s"]) {
  const parsed = box.parseBox(fs.readFileSync(f));
  const out = [];
  box.scanBox(parsed, (b) => { if (b.type === "stpp" || b.type === "tx3g") out.push("STPP-BOX: " + JSON.stringify(b).slice(0, 400)); });
  const samples = [];
  box.scanBox(parsed, (b) => { if (b.type === "mdat") { const s = b.data ? b.data : b._raw; samples.push(s.length); } });
  console.log("==", f);
  console.log(out.join("\n") || "(no stpp/tx3g box)");
  if (parsed.$media && parsed.$media.$items) {}
  // dump mdat content as text preview
  box.scanBox(parsed, (b) => { if (b.type === "mdat") { const u8 = b.data; const txt = Buffer.from(u8.buffer ? u8.buffer : u8, u8.byteOffset, u8.byteLength).toString("latin1"); console.log("MDAT", u8.byteLength, "bytes preview:", JSON.stringify(txt.slice(0, 350))); } });
}
