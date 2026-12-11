import { useEffect, useState } from "react";
import { api } from "./api";

interface BIPEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

let deferred: BIPEvent | null = null;
const listeners = new Set<() => void>();
if (typeof window !== "undefined") {
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferred = e as BIPEvent;
    listeners.forEach((l) => l());
  });
  window.addEventListener("appinstalled", () => {
    deferred = null;
    localStorage.setItem("venator_installed", "1");
    listeners.forEach((l) => l());
  });
}

export function isStandalone(): boolean {
  return window.matchMedia?.("(display-mode: standalone)").matches || (navigator as any).standalone === true;
}

export function isIOS(): boolean {
  return /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
}

/** Install-to-home-screen state: native prompt on Chrome/Edge/Android, instructions on iOS Safari. */
export function useInstall() {
  const [, force] = useState(0);
  useEffect(() => {
    const l = () => force((x) => x + 1);
    listeners.add(l);
    return () => {
      listeners.delete(l);
    };
  }, []);
  const installed = isStandalone() || localStorage.getItem("venator_installed") === "1";
  return {
    canPrompt: !!deferred,
    ios: isIOS() && !isStandalone(),
    installed,
    prompt: async () => {
      if (!deferred) return false;
      await deferred.prompt();
      const r = await deferred.userChoice;
      deferred = null;
      force((x) => x + 1);
      return r.outcome === "accepted";
    },
  };
}

export function registerSW() {
  if ("serviceWorker" in navigator && location.protocol !== "file:") {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js").catch(() => null);
    });
  }
}

function b64ToUint8(b64: string): Uint8Array {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from([...raw].map((c) => c.charCodeAt(0)));
}

export function pushSupported(): boolean {
  return "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
}

export async function currentPushSubscription(): Promise<PushSubscription | null> {
  if (!pushSupported()) return null;
  const reg = await navigator.serviceWorker.getRegistration();
  return reg ? reg.pushManager.getSubscription() : null;
}

/** Ask permission, subscribe with the server's VAPID key, register the subscription. */
export async function enablePush(): Promise<void> {
  if (!pushSupported()) throw new Error("This browser does not support push notifications" + (isIOS() ? " – on iPhone, install the app to the home screen first (iOS 16.4+)." : "."));
  const perm = await Notification.requestPermission();
  if (perm !== "granted") throw new Error("Notifications were blocked – allow them in the browser's site settings.");
  const reg = (await navigator.serviceWorker.getRegistration()) || (await navigator.serviceWorker.register("/sw.js"));
  await navigator.serviceWorker.ready;
  const { public_key } = await api.get<{ public_key: string }>("/api/push/key");
  let sub = await reg.pushManager.getSubscription();
  if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToUint8(public_key) as BufferSource });
  const j = sub.toJSON();
  await api.post("/api/push/subscribe", { endpoint: j.endpoint, keys: j.keys });
}

export async function disablePush(): Promise<void> {
  const sub = await currentPushSubscription();
  if (!sub) return;
  const j = sub.toJSON();
  await api.post("/api/push/unsubscribe", { endpoint: j.endpoint, keys: j.keys });
  await sub.unsubscribe();
}
