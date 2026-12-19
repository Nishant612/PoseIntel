import http from "k6/http";
import { check } from "k6";
export const options = {
  scenarios: { burst: { executor: "per-vu-iterations", vus: 100, iterations: 4, maxDuration: "50s" } },
  thresholds: { checks: ["rate==1"], http_req_failed: ["rate==0"], http_reqs: ["count==400"] },
  summaryTrendStats: ["avg", "med", "p(95)", "p(99)", "max"]
};
export default function () {
  const response = http.get("http://host.docker.internal:" + __ENV.PORT + "/v1/cameras", {
    headers: { Authorization: "Bearer " + __ENV.TOKEN }, timeout: "5s"
  });
  check(response, { "tenant camera list": r => r.status === 200 && r.json().length === 1 && r.json()[0].name === "Lab" });
}
export function handleSummary(data) {
  return { stdout: JSON.stringify(data.metrics, null, 2) };
}
