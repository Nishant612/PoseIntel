import {
  BarChart,
  Bar,
  ResponsiveContainer,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from "recharts";
import { size } from "./inventory";
export type Metrics = {
  admin: boolean;
  total: number;
  ready: number;
  failed: number;
  jobs: number;
  storage: number;
  rate: number | null;
  activity: { day: string; n: number }[];
  distribution: { status: string; n: number }[];
  active: boolean;
  limits: { maxBytes: number };
};
export function Summary({ data: m }: { data: Metrics }) {
  const cards = {
    "Total videos": m.total,
    "Verified uploads": m.ready,
    "Failed uploads": m.failed,
    "Processing jobs": m.jobs,
    "Storage used": size(m.storage),
    "Upload success": m.rate === null ? "—" : m.rate + "%",
  };
  return (
    <>
      <div className="grid grid-cols-2 lg:grid-cols-3 2xl:grid-cols-6 gap-3">
        {Object.entries(cards).map(([title, value]) => (
          <section key={title}>
            <small>{title}</small>
            <div className="text-2xl font-semibold mt-1">{value}</div>
          </section>
        ))}
      </div>
      <div className="grid lg:grid-cols-2 gap-4">
        <section>
          <h2>Uploads · last 7 days (UTC)</h2>
          <ResponsiveContainer width="100%" height={218}>
            <BarChart data={m.activity}>
              <XAxis dataKey="day" fontSize={11} />
              <YAxis width={30} allowDecimals={false} />
              <CartesianGrid vertical={false} stroke="#e6ebf4" />
              <Tooltip />
              <Bar
                name="Videos"
                dataKey="n"
                fill="#255ace"
                radius={[5, 5, 0, 0]}
              />
            </BarChart>
          </ResponsiveContainer>
        </section>
        <section>
          <h2>Upload status</h2>
          {m.total ? (
            <ResponsiveContainer
              width="100%"
              height={Math.max(218, m.distribution.length * 34)}
            >
              <BarChart layout="vertical" data={m.distribution}>
                <XAxis type="number" allowDecimals={false} />
                <YAxis
                  width={115}
                  type="category"
                  dataKey="status"
                  fontSize={10}
                />
                <Tooltip />
                <Bar
                  name="Videos"
                  dataKey="n"
                  fill="#14847c"
                  radius={[0, 5, 5, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <p>No videos yet.</p>
          )}
        </section>
      </div>
    </>
  );
}
