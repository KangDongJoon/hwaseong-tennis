// 서비스 워커: 사이트 탭이 닫혀 있어도 푸시가 오면 브라우저가 이 파일을 깨워 알림을 띄운다.

self.addEventListener("push", (event) => {
  let data = { title: "화성 테니스 빈코트", body: "", url: "/" };
  try {
    data = { ...data, ...event.data.json() };
  } catch {
    // 내용이 JSON이 아니면 기본 문구로 띄운다.
  }
  event.waitUntil(
    self.registration.showNotification(data.title, {
      body: data.body,
      data: { url: data.url },
      tag: "vacancy", // 새 알림이 오면 이전 알림을 대신한다. 지난 빈자리가 쌓이지 않게 한다.
      renotify: true,
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = new URL(event.notification.data?.url || "/", self.location.origin).href;
  event.waitUntil(self.clients.openWindow(url));
});
