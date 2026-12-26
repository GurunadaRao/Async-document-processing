// A small first load test. Without ID_TOKEN only the public route is called.
// One token is one user, who is limited to 120 requests a minute.
import http from "k6/http";
import { check, sleep } from "k6";

export const options = {
  vus: 10,
  duration: "1m",
  thresholds: { http_req_failed: ["rate<0.005"], http_req_duration: ["p(95)<500"] },
};

export default function () {
  check(http.get(`${__ENV.BASE_URL}/v1/auth/config`), { "config 200": (r) => r.status === 200 });
  if (__ENV.ID_TOKEN && __VU === 1) {
    const headers = { Authorization: `Bearer ${__ENV.ID_TOKEN}` };
    check(http.get(`${__ENV.BASE_URL}/v1/cases`, { headers }), { "cases 200": (r) => r.status === 200 });
  }
  sleep(1);
}
