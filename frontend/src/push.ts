import { fetchPushPublicKey } from "./api";
import type { PushSubscriptionInput } from "./types";

export type PushSupport = "ok" | "unsupported" | "ios-home-screen" | "denied";

function isIos(): boolean {
  return /iPad|iPhone|iPod/.test(navigator.userAgent);
}

function isStandalone(): boolean {
  return window.matchMedia("(display-mode: standalone)").matches;
}

/** 이 브라우저에서 웹 푸시를 받을 수 있는지. */
export function pushSupport(): PushSupport {
  if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
    // 아이폰 사파리는 홈 화면에 추가해서 열었을 때만 푸시 API가 생긴다.
    return isIos() && !isStandalone() ? "ios-home-screen" : "unsupported";
  }
  return Notification.permission === "denied" ? "denied" : "ok";
}

// VAPID 공개키(base64url)를 브라우저가 받는 바이트 배열로 바꾼다.
function toBytes(base64url: string): Uint8Array {
  const base64 = (base64url + "=".repeat((4 - (base64url.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/");
  return Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
}

/** 알림 권한을 받고, 이 브라우저의 푸시 구독을 만들거나 기존 구독을 돌려준다. */
export async function subscribePush(): Promise<PushSubscriptionInput> {
  const permission = await Notification.requestPermission();
  if (permission !== "granted") throw new Error("알림 권한을 허용해야 받을 수 있습니다");

  const registration = await navigator.serviceWorker.register("/sw.js");
  await navigator.serviceWorker.ready;
  const existing = await registration.pushManager.getSubscription();
  const subscription =
    existing ??
    (await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: toBytes((await fetchPushPublicKey()).public_key),
    }));

  const json = subscription.toJSON();
  if (!json.endpoint || !json.keys?.p256dh || !json.keys?.auth) throw new Error("구독 정보를 만들지 못했습니다");
  return { endpoint: json.endpoint, keys: { p256dh: json.keys.p256dh, auth: json.keys.auth } };
}
