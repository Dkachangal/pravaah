import { Platform } from "react-native";
import * as Notifications from "expo-notifications";
import { AndroidImportance } from "expo-notifications";
import * as TaskManager from "expo-task-manager";
import * as BackgroundTask from "expo-background-task";
import { performSync, BG_INTERVAL_MIN } from "./sync";
import { KEYS, loadPrefs, patchMeta, readJson } from "./storage";
import { buildSpotlight, NotifEvent, Snapshot } from "./derive";

export const BG_TASK = "pravaah-bg-sync";
const CH_ALERTS = "pravaah-alerts";
const CH_INSIGHTS = "pravaah-insights";
const native = Platform.OS !== "web";

if (native) {
  try {
    Notifications.setNotificationHandler({
      handleNotification: async () => ({
        shouldShowBanner: true,
        shouldShowList: true,
        shouldPlaySound: true,
        shouldSetBadge: false,
      }),
    });
  } catch {}
}

export async function ensureNotifPermission(ask = true): Promise<boolean> {
  if (!native) return false;
  try {
    if (Platform.OS === "android") {
      await Promise.all([
        Notifications.setNotificationChannelAsync(CH_ALERTS, {
          name: "Pravaah · Live Alerts",
          description: "Chat replies, live video drops, task completions & system alerts",
          importance: AndroidImportance.HIGH,
          vibrationPattern: [0, 80, 60, 100],
          lightColor: "#FFC93C",
          enableLights: true,
          enableVibrate: true,
        }),
        Notifications.setNotificationChannelAsync(CH_INSIGHTS, {
          name: "Pravaah · Channel Insights",
          description: "Fresh YouTube Shorts & Instagram Reels growth spotlights and trend radar",
          importance: AndroidImportance.HIGH,
          vibrationPattern: [0, 120],
          lightColor: "#3D6BFF",
          enableLights: true,
          enableVibrate: true,
        }),
      ]);
    }
    const cur = await Notifications.getPermissionsAsync();
    if (cur.granted) return true;
    if (!ask || cur.canAskAgain === false) return false;
    return (await Notifications.requestPermissionsAsync()).granted;
  } catch {
    return false;
  }
}

async function scheduleEvent(e: NotifEvent) {
  const channelId = e.cat === "insights" ? CH_INSIGHTS : CH_ALERTS;
  const color = e.cat === "insights" ? "#3D6BFF" : "#FFC93C";
  await Notifications.scheduleNotificationAsync({
    content: {
      title: e.title,
      subtitle: e.subtitle || "Pravaah",
      body: e.body,
      data: { url: e.url, category: e.cat },
      sound: "default",
      ...(Platform.OS === "android" ? { color } : {}),
    },
    trigger: Platform.OS === "android" ? { channelId } : null,
  });
}

export async function notifyEvents(events: NotifEvent[]): Promise<number> {
  if (!native || !events.length) return 0;
  const prefs = await loadPrefs();
  const allowed = events.filter((e) => prefs.notif[e.cat]);
  if (!allowed.length || !(await ensureNotifPermission(false))) return 0;
  const shown = allowed.slice(0, 4);
  if (allowed.length > 4) {
    shown.push({
      cat: "system",
      title: "⚡ Pravaah Digest",
      subtitle: "More Updates",
      body: `+${allowed.length - 4} more updates waiting inside the app.`,
      url: "/",
    });
  }
  for (const e of shown) {
    try { await scheduleEvent(e); } catch {}
  }
  await patchMeta({ lastNotifAt: Date.now() });
  return shown.length;
}

if (native) {
  try {
    TaskManager.defineTask(BG_TASK, async () => {
      try {
        const prefs = await loadPrefs();
        if (!prefs.bgSync) return BackgroundTask.BackgroundTaskResult.Success;
        const { events } = await performSync("bg");
        await notifyEvents(events);
        await patchMeta({ lastBgAt: Date.now(), lastBgOk: true });
        return BackgroundTask.BackgroundTaskResult.Success;
      } catch {
        await patchMeta({ lastBgAt: Date.now(), lastBgOk: false });
        return BackgroundTask.BackgroundTaskResult.Failed;
      }
    });
  } catch {}
}

export async function setBackgroundSync(on: boolean): Promise<string> {
  if (!native) return "Background sync is not available on web";
  try {
    const status = await BackgroundTask.getStatusAsync();
    if (status === BackgroundTask.BackgroundTaskStatus.Restricted) return "Restricted by the OS (battery saver?)";
    const registered = await TaskManager.isTaskRegisteredAsync(BG_TASK);
    if (on && !registered) await BackgroundTask.registerTaskAsync(BG_TASK, { minimumInterval: BG_INTERVAL_MIN });
    if (!on && registered) await BackgroundTask.unregisterTaskAsync(BG_TASK);
    return on ? `Every ~${BG_INTERVAL_MIN} min` : "Off";
  } catch (e: any) {
    return `Unavailable: ${String(e?.message || e).slice(0, 80)}`;
  }
}

/** Sends a real spotlight insight notification pulled from the cached snapshot. */
export async function sendTestNotification(): Promise<boolean> {
  if (!native) return false;
  const ok = await ensureNotifPermission(true);
  if (!ok) return false;
  const snap = await readJson<Snapshot | null>(KEYS.snap, null);
  await scheduleEvent(buildSpotlight(snap));
  return true;
}
