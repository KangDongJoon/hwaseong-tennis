// 서비스 워커: 사이트 탭이 닫혀 있어도 푸시가 오면 브라우저가 이 파일을 깨워 알림을 띄운다.

self.addEventListener("push", (event) => {
  let data = { title: "화성 테니스 빈코트", body: "", url: "/", token: null };
  try {
    data = { ...data, ...event.data.json() };
  } catch {
    // 내용이 JSON이 아니면 기본 문구로 띄운다.
  }
  event.waitUntil(
    self.registration.showNotification(data.title, {
      body: data.body,
      data: { url: data.url, token: data.token },
      // 알림 조건마다 새 알림이 이전 알림을 대신한다. 지난 빈자리가 쌓이지 않게 한다.
      tag: data.token ? `vacancy-${data.token}` : "vacancy",
      renotify: true,
      // 버튼은 안드로이드·PC 크롬/엣지에서 보인다. 아이폰은 버튼을 지원하지 않는다.
      actions: data.token ? [{ action: "unsubscribe", title: "이 알림 끄기" }] : [],
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const { url, token } = event.notification.data || {};

  if (event.action === "unsubscribe" && token) {
    // 404(이미 지워짐)여도 목적은 같으므로 결과를 따지지 않는다. 화면의 알림 목록은 다음에 열 때 정리된다.
    event.waitUntil(
      fetch(`/api/alerts/${encodeURIComponent(token)}`, { method: "DELETE" })
        .catch(() => {})
        .then(() =>
          self.registration.showNotification("알림을 껐습니다", {
            body: "이 조건의 빈자리 알림을 더 보내지 않습니다.",
            tag: `vacancy-${token}`,
          }),
        ),
    );
    return;
  }

  event.waitUntil(self.clients.openWindow(new URL(url || "/", self.location.origin).href));
});
