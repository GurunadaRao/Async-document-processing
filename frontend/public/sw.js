// Shows a pushed notification. The message carries the tracking ID and what happened, never
// complaint text. Keep the wording in step with src/lib/notifications.ts.
const NOTICE = {
  submitted: "Your report was received",
  started: "Work has started",
  resolved: "Resolved",
  disputed: "The resolution was disputed",
  assigned: "Assigned to your department",
  escalated: "Escalated to you",
};
const CASE_ID = /^[0-9a-f-]{36}$/;

self.addEventListener("push", (event) => {
  const data = event.data?.json()?.data ?? {};
  event.waitUntil(
    self.registration.showNotification(NOTICE[data.kind] ?? "NagarSethu", {
      body: data.tracking_id ?? "",
      tag: `${data.case_id} ${data.kind}`,
      data: { url: CASE_ID.test(data.case_id) ? `/cases/${data.case_id}` : "/notifications" },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(self.clients.openWindow(event.notification.data.url));
});
