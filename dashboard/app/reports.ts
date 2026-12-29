import { labels, metrics, Session, title } from "./monitor-types";
function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a"); a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export function exportCsv(s: Session) {
  const rows: (string | number)[][] = [
    ["Session", s.name], ["Started", s.createdAt], ["Source", s.source],
    ...Object.entries(metrics(s.stats)), ...labels.map(k => [title(k), s.stats.counts[k] ?? 0]),
    [], ["Second", "Detections", ...labels.map(title)],
    ...s.stats.timeline.map(b => [b.second, b.people, ...labels.map(k => b.counts[k] ?? 0)]),
  ];
  const csv = rows.map(r => r.map(v => '"' + String(v).replaceAll('"', '""') + '"').join(",")).join("\r\n");
  download(new Blob([csv], { type: "text/csv;charset=utf-8" }), "poseintel-" + s.id + ".csv");
}
// A small, self-contained text PDF with a page for each group of 45 lines.
export function exportPdf(s: Session) {
  const lines = ["PoseIntel session report", s.name, "Started: " + s.createdAt,
    "Source: " + s.source, "", ...Object.entries(metrics(s.stats)).map(([k,v]) => k + ": " + v),
    "", "Posture distribution", ...labels.map(k => title(k) + ": " + (s.stats.counts[k] ?? 0)),
    "", "Time (seconds) | Detections | " + labels.map(title).join(" | "),
    ...s.stats.timeline.map(b => [b.second, b.people, ...labels.map(k => b.counts[k] ?? 0)].join(" | ")),
  ].map(x => String(x).replace(/[^\x20-\x7e]/g, "?").replace(/[\\()]/g, "\\$&"));
  const pages: string[][] = [];
  for (let i = 0; i < lines.length; i += 45) pages.push(lines.slice(i, i + 45));
  const objects: string[] = ["<< /Type /Catalog /Pages 2 0 R >>", "",
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"];
  const refs: string[] = [];
  for (const page of pages) {
    const n = objects.length + 1; refs.push(n + " 0 R");
    const stream = "BT /F1 10 Tf 45 800 Td 15 TL " + page.map(l => "(" + l + ") Tj T*").join("\n") + " ET";
    objects.push("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents " + (n+1) + " 0 R >>");
    objects.push("<< /Length " + stream.length + " >>\nstream\n" + stream + "\nendstream");
  }
  objects[1] = "<< /Type /Pages /Count " + pages.length + " /Kids [" + refs.join(" ") + "] >>";
  let pdf = "%PDF-1.4\n"; const offsets = [0];
  objects.forEach((o,i) => { offsets.push(pdf.length); pdf += (i+1) + " 0 obj\n" + o + "\nendobj\n"; });
  const xref = pdf.length;
  pdf += "xref\n0 " + offsets.length + "\n0000000000 65535 f \n";
  offsets.slice(1).forEach(n => { pdf += String(n).padStart(10, "0") + " 00000 n \n"; });
  pdf += "trailer\n<< /Size " + offsets.length + " /Root 1 0 R >>\nstartxref\n" + xref + "\n%%EOF";
  download(new Blob([pdf], { type: "application/pdf" }), "poseintel-" + s.id + ".pdf");
}
