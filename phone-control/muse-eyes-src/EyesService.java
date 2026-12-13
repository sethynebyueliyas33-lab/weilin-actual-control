package com.muse.eyes;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.graphics.Bitmap;
import android.graphics.Path;
import android.hardware.HardwareBuffer;
import android.os.Build;
import android.util.Base64;
import android.view.Display;
import android.graphics.Rect;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayDeque;
import java.util.concurrent.Semaphore;

/**
 * Resident "eyes": walks the active window's accessibility tree on
 * window events (throttled) and serves compact JSON snapshots over a
 * token-protected TCP socket (port 27183, reached via tailnet).
 *
 * Protocol (line-delimited JSON, UTF-8):
 *   client -> {"token":"..."}          (must be first line)
 *   client -> {"cmd":"ping"}           server -> {"ok":true,...}
 *   client -> {"cmd":"snapshot"}       server -> one-line snapshot
 *   client -> {"cmd":"watch"}          server -> snapshot now, then
 *                                        one line per tree change
 *   client -> {"cmd":"shot","scale":0.33,"quality":65}
 *     on-device downscaled JPEG (base64) -- video-surface fallback
 *   client -> {"cmd":"gesture",...}    server -> {"ok":true,...}
 *     touch-point injection via dispatchGesture (needs
 *     canPerformGestures): kinds tap/longpress/swipe/pinch with
 *     eased, slightly curved paths -- the human-hand channel.
 *     e.g. {"cmd":"gesture","kind":"pinch","x":630,"y":1400,
 *           "scale":0.5,"ms":500}
 *           {"cmd":"gesture","kind":"swipe","x1":630,"y1":1900,
 *            "x2":630,"y2":1100,"ms":300}
 * Auth success is silent (no ack line) so the next line read is the
 * command response; auth failure returns an error line and closes.
 */
public class EyesService extends AccessibilityService {
    static final int PORT = 27183;
    private static final int MAX_NODES = 400;
    private static final int MAX_TEXT = 200;
    private static final long THROTTLE_MS = 150;

    private static volatile boolean running = false;
    public static boolean isRunning() { return running; }

    private final Object lock = new Object();
    private String latestJson = null;   // guarded by lock
    private String latestHash = "";     // guarded by lock
    private long version = 0;           // guarded by lock
    private volatile String lastActivity = null;
    private volatile long lastEventAt = 0;
    // Notification events (WeChat new-message trigger for the BOT loop):
    // JSON lines, drained by {"cmd":"notifs"}.
    static final ArrayDeque<String> notifs = new ArrayDeque<>();

    /** Shared queue entry for NotifListener (NotificationListenerService). */
    static void addNotif(String pkg, String title, String body,
                         String text, int userId) {
        try {
            JSONObject o = new JSONObject();
            o.put("ts", System.currentTimeMillis() / 1000.0);
            o.put("pkg", pkg);
            o.put("title", title);
            o.put("body", body);
            o.put("text", text);
            o.put("user", userId);
            o.put("src", "nls");
            synchronized (notifs) {
                notifs.addLast(o.toString());
                while (notifs.size() > 100) notifs.pollFirst();
            }
        } catch (Exception ignored) { }
    }
    private ServerSocket server;
    // 2026-12-13: 4 slots + no socket timeout = dead relay conns
    // (half-open after tunnel drops) wedged the server forever:
    // Recv-Q 51, gesture/ping dead while snapshot cache lived.
    // 8 slots + SoTimeout below reap idle/dead clients.
    private final Semaphore clientSlots = new Semaphore(8);

    @Override protected void onServiceConnected() {
        super.onServiceConnected();
        startServer();
        refresh();
    }

    @Override public void onInterrupt() { }

    @Override public boolean onUnbind(android.content.Intent intent) {
        stopServer();
        return super.onUnbind(intent);
    }

    @Override public void onDestroy() {
        stopServer();
        super.onDestroy();
    }

    @Override public void onAccessibilityEvent(AccessibilityEvent event) {
        if (event == null) return;
        if (event.getEventType()
                == AccessibilityEvent.TYPE_NOTIFICATION_STATE_CHANGED) {
            captureNotif(event);
            return;
        }
        if (event.getEventType() == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED
                && event.getClassName() != null) {
            String cls = event.getClassName().toString();
            // Activity class names are fully qualified; widget classes
            // (android.widget.*) also arrive here on some OEMs.
            if (!cls.startsWith("android.widget.")
                    && !cls.startsWith("android.view.")) {
                lastActivity = cls;
            }
        }
        long now = System.currentTimeMillis();
        if (now - lastEventAt < THROTTLE_MS) return;
        lastEventAt = now;
        refresh();
    }

    private void captureNotif(AccessibilityEvent event) {
        try {
            String pkg = event.getPackageName() == null ? ""
                : event.getPackageName().toString();
            StringBuilder text = new StringBuilder();
            for (CharSequence cs : event.getText()) {
                if (text.length() > 0) text.append(" | ");
                text.append(cs);
            }
            String title = "", body = "";
            android.os.Parcelable p = event.getParcelableData();
            if (p instanceof android.app.Notification) {
                android.os.Bundle ex =
                    ((android.app.Notification) p).extras;
                if (ex != null) {
                    CharSequence t = ex.getCharSequence(
                        android.app.Notification.EXTRA_TITLE);
                    CharSequence b = ex.getCharSequence(
                        android.app.Notification.EXTRA_TEXT);
                    CharSequence bb = ex.getCharSequence(
                        android.app.Notification.EXTRA_BIG_TEXT);
                    if (t != null) title = t.toString();
                    if (bb != null) body = bb.toString();
                    else if (b != null) body = b.toString();
                }
            }
            JSONObject o = new JSONObject();
            o.put("ts", System.currentTimeMillis() / 1000.0);
            o.put("pkg", pkg);
            o.put("title", title);
            o.put("body", body);
            o.put("text", text.toString());
            synchronized (notifs) {
                notifs.addLast(o.toString());
                while (notifs.size() > 100) notifs.pollFirst();
            }
        } catch (Exception ignored) { }
    }

    private String drainNotifs() {
        JSONArray arr = new JSONArray();
        synchronized (notifs) {
            String s;
            while ((s = notifs.pollFirst()) != null) {
                try { arr.put(new JSONObject(s)); }
                catch (Exception ignored) { }
            }
        }
        return "{\"ok\":true,\"notifs\":" + arr.toString() + "}";
    }

    /** Rebuild snapshot from the active window; bump version + wake
     *  watchers only when the tree content actually changed. */
    private void refresh() {
        try {
            AccessibilityNodeInfo root = getRootInActiveWindow();
            String pkg = null;
            JSONArray nodes = new JSONArray();
            boolean truncated = false;
            if (root != null) {
                if (root.getPackageName() != null)
                    pkg = root.getPackageName().toString();
                truncated = walk(root, nodes);
            }
            // Hash over content only (not ts) so identical trees
            // do not produce watch pushes.
            String content = pkg + "|" + lastActivity + "|" + nodes.toString();
            String hash = sha256(content);
            synchronized (lock) {
                if (hash.equals(latestHash) && latestJson != null) return;
                latestHash = hash;
                version++;
                JSONObject snap = new JSONObject();
                snap.put("ts", System.currentTimeMillis() / 1000.0);
                snap.put("version", version);
                snap.put("package", pkg == null ? JSONObject.NULL : pkg);
                snap.put("activity",
                    lastActivity == null ? JSONObject.NULL : lastActivity);
                snap.put("count", nodes.length());
                snap.put("truncated", truncated);
                snap.put("nodes", nodes);
                latestJson = snap.toString();
                lock.notifyAll();
            }
        } catch (Exception ignored) {
            // Never crash the service on a bad tree.
        }
    }

    /** Iterative DFS. Returns true if node cap was hit. */
    private boolean walk(AccessibilityNodeInfo root, JSONArray out)
            throws Exception {
        ArrayDeque<AccessibilityNodeInfo> stack = new ArrayDeque<>();
        stack.push(root);
        boolean truncated = false;
        Rect bounds = new Rect();
        while (!stack.isEmpty()) {
            AccessibilityNodeInfo node = stack.pop();
            // Push children first (reverse order keeps DFS order),
            // then describe this node, then recycle it.
            int childCount = node.getChildCount();
            AccessibilityNodeInfo[] children =
                new AccessibilityNodeInfo[childCount];
            for (int i = 0; i < childCount; i++)
                children[i] = node.getChild(i);
            for (int i = childCount - 1; i >= 0; i--)
                if (children[i] != null) stack.push(children[i]);

            String text = cap(node.getText());
            String desc = cap(node.getContentDescription());
            boolean clickable = node.isClickable();
            boolean editable = node.isEditable();
            boolean interesting = !text.isEmpty() || !desc.isEmpty()
                || clickable || editable || node.isScrollable()
                || node.isCheckable();
            if (interesting && node.isVisibleToUser()) {
                if (out.length() >= MAX_NODES) {
                    truncated = true;
                } else {
                    node.getBoundsInScreen(bounds);
                    JSONObject n = new JSONObject();
                    if (!text.isEmpty()) n.put("t", text);
                    if (!desc.isEmpty()) n.put("d", desc);
                    n.put("c", shortClass(node.getClassName()));
                    JSONArray b = new JSONArray();
                    b.put(bounds.left); b.put(bounds.top);
                    b.put(bounds.right); b.put(bounds.bottom);
                    n.put("b", b);
                    if (clickable) n.put("k", true);
                    if (editable) n.put("e", true);
                    if (node.isScrollable()) n.put("s", true);
                    if (node.isFocused()) n.put("f", true);
                    if (node.isCheckable()) n.put("ck", node.isChecked());
                    String viewId = node.getViewIdResourceName();
                    if (viewId != null) {
                        int slash = viewId.lastIndexOf('/');
                        n.put("i", slash >= 0
                            ? viewId.substring(slash + 1) : viewId);
                    }
                    out.put(n);
                }
            }
            if (node != root) {
                try { node.recycle(); } catch (Exception ignored) { }
            }
            if (truncated && stack.size() > 2000) {
                // Drain + recycle the rest without describing.
                while (!stack.isEmpty()) {
                    try { stack.pop().recycle(); }
                    catch (Exception ignored) { }
                }
                break;
            }
        }
        try { root.recycle(); } catch (Exception ignored) { }
        return truncated;
    }

    private static String cap(CharSequence cs) {
        if (cs == null) return "";
        String s = cs.toString().trim();
        return s.length() > MAX_TEXT ? s.substring(0, MAX_TEXT) : s;
    }

    private static String shortClass(CharSequence cs) {
        if (cs == null) return "";
        String s = cs.toString();
        int dot = s.lastIndexOf('.');
        return dot >= 0 ? s.substring(dot + 1) : s;
    }

    private static String sha256(String s) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256")
                .digest(s.getBytes(StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder();
            for (byte by : digest) sb.append(String.format("%02x", by));
            return sb.toString();
        } catch (Exception e) {
            return Integer.toHexString(s.hashCode());
        }
    }

    // ------------------------------------------------------------ socket

    private void startServer() {
        if (running) return;
        Thread t = new Thread(new Runnable() {
            @Override public void run() {
                try {
                    server = new ServerSocket(PORT);
                    server.setReuseAddress(true);
                    running = true;
                    while (running) {
                        final Socket client = server.accept();
                        if (!clientSlots.tryAcquire()) {
                            client.close();
                            continue;
                        }
                        Thread ct = new Thread(new Runnable() {
                            @Override public void run() {
                                try { handle(client); }
                                catch (Exception ignored) { }
                                finally {
                                    clientSlots.release();
                                    try { client.close(); }
                                    catch (Exception ignored) { }
                                }
                            }
                        });
                        ct.setDaemon(true);
                        ct.start();
                    }
                } catch (Exception e) {
                    running = false;
                }
            }
        });
        t.setDaemon(true);
        t.start();
    }

    private void stopServer() {
        running = false;
        try { if (server != null) server.close(); }
        catch (Exception ignored) { }
        synchronized (lock) { lock.notifyAll(); }
    }

    private void handle(Socket client) throws Exception {
        client.setTcpNoDelay(true);
        client.setKeepAlive(true);
        // Reap idle/dead clients so slots recycle (watch conns only
        // write after the cmd line, so a read timeout is safe there;
        // cmd conns idle >60s get dropped and eyesd reconnects).
        client.setSoTimeout(60000);
        BufferedReader in = new BufferedReader(new InputStreamReader(
            client.getInputStream(), StandardCharsets.UTF_8));
        BufferedWriter out = new BufferedWriter(new OutputStreamWriter(
            client.getOutputStream(), StandardCharsets.UTF_8));

        String first = in.readLine();
        if (first == null || !tokenMatches(first)) {
            writeLine(out, "{\"ok\":false,\"error\":\"auth\"}");
            return;
        }
        String line;
        while ((line = in.readLine()) != null) {
            String cmd = "";
            try { cmd = new JSONObject(line).optString("cmd", ""); }
            catch (Exception ignored) { }
            if ("ping".equals(cmd)) {
                long v;
                synchronized (lock) { v = version; }
                writeLine(out, "{\"ok\":true,\"version\":" + v
                    + ",\"service\":true}");
            } else if ("snapshot".equals(cmd)) {
                refresh();
                writeLine(out, currentJson());
            } else if ("watch".equals(cmd)) {
                watch(out);
                return;
            } else if ("shot".equals(cmd)) {
                writeLine(out, doShot(new JSONObject(line)));
            } else if ("gesture".equals(cmd)) {
                writeLine(out, doGesture(new JSONObject(line)));
            } else if ("notifs".equals(cmd)) {
                writeLine(out, drainNotifs());
            } else {
                writeLine(out, "{\"ok\":false,\"error\":\"unknown cmd\"}");
            }
        }
    }

    private boolean tokenMatches(String line) {
        try {
            String given = new JSONObject(line).optString("token", "");
            return MessageDigest.isEqual(
                given.getBytes(StandardCharsets.UTF_8),
                Token.VALUE.getBytes(StandardCharsets.UTF_8));
        } catch (Exception e) {
            return false;
        }
    }

    private String currentJson() {
        synchronized (lock) {
            if (latestJson != null) return latestJson;
        }
        return "{\"ts\":" + (System.currentTimeMillis() / 1000.0)
            + ",\"version\":0,\"package\":null,\"activity\":null,"
            + "\"count\":0,\"truncated\":false,\"nodes\":[]}";
    }

    private void watch(BufferedWriter out) throws Exception {
        long sentVersion = -1;
        while (running) {
            String json;
            synchronized (lock) {
                while (running && version == sentVersion) {
                    lock.wait(30000);
                }
                if (!running) return;
                sentVersion = version;
                json = latestJson;
            }
            if (json != null) writeLine(out, json);
        }
    }

    // ------------------------------------------------ touch-point
    // Human-hand gestures: eased paths with a slight arc, injected
    // by the accessibility framework (true multi-touch for pinch).
    private Path easedPath(float x1, float y1, float x2, float y2) {
        Path p = new Path();
        p.moveTo(x1, y1);
        float mx = (x1 + x2) / 2f, my = (y1 + y2) / 2f;
        float dx = x2 - x1, dy = y2 - y1;
        float len = (float) Math.hypot(dx, dy);
        float bow = Math.min(24f, len * 0.03f);   // gentle hand arc
        if (len > 1) {
            mx += -dy / len * bow;
            my += dx / len * bow;
        }
        p.quadTo(mx, my, x2, y2);
        return p;
    }

    private String doGesture(JSONObject req) {
        try {
            String kind = req.optString("kind", "");
            long ms = Math.max(50, Math.min(5000, req.optLong("ms", 300)));
            GestureDescription.Builder b = new GestureDescription.Builder();
            if ("tap".equals(kind) || "longpress".equals(kind)) {
                float x = (float) req.optDouble("x"), y = (float) req.optDouble("y");
                Path p = new Path();
                p.moveTo(x, y);
                p.lineTo(x + 1, y + 1);
                b.addStroke(new GestureDescription.StrokeDescription(
                    p, 0, "tap".equals(kind) ? Math.min(ms, 120) : ms));
            } else if ("swipe".equals(kind) || "fling".equals(kind)) {
                b.addStroke(new GestureDescription.StrokeDescription(
                    easedPath((float) req.optDouble("x1"),
                              (float) req.optDouble("y1"),
                              (float) req.optDouble("x2"),
                              (float) req.optDouble("y2")), 0, ms));
            } else if ("doubletap".equals(kind)) {
                float x = (float) req.optDouble("x"), y = (float) req.optDouble("y");
                Path p = new Path(); p.moveTo(x, y); p.lineTo(x + 1, y + 1);
                b.addStroke(new GestureDescription.StrokeDescription(p, 0, 70));
                Path p2 = new Path(); p2.moveTo(x, y); p2.lineTo(x + 1, y + 1);
                b.addStroke(new GestureDescription.StrokeDescription(p2, 210, 70));
            } else if ("rotate".equals(kind)) {
                float x = (float) req.optDouble("x"), y = (float) req.optDouble("y");
                double deg = Math.toRadians(req.optDouble("deg", 45));
                float r = 300f;
                for (int sgn = -1; sgn <= 1; sgn += 2) {
                    Path p = new Path();
                    for (int i = 0; i <= 10; i++) {
                        double a = deg * i / 10.0;
                        float px = x + sgn * (float) (r * Math.cos(a));
                        float py = y + sgn * (float) (r * Math.sin(a));
                        if (i == 0) p.moveTo(px, py); else p.lineTo(px, py);
                    }
                    b.addStroke(new GestureDescription.StrokeDescription(p, 0, ms));
                }
            } else if ("pinch".equals(kind)) {
                float x = (float) req.optDouble("x"), y = (float) req.optDouble("y");
                double scale = req.optDouble("scale", 0.5);
                float start = 260f;
                float end = (float) Math.max(40, Math.min(600, start * scale));
                b.addStroke(new GestureDescription.StrokeDescription(
                    easedPath(x - start, y, x - end, y), 0, ms));
                b.addStroke(new GestureDescription.StrokeDescription(
                    easedPath(x + start, y, x + end, y), 0, ms));
            } else {
                return "{\"ok\":false,\"error\":\"unknown gesture kind\"}";
            }
            final boolean[] done = {false};
            final boolean[] ok = {false};
            boolean sent = dispatchGesture(b.build(),
                new GestureResultCallback() {
                    @Override public void onCompleted(
                            GestureDescription g) {
                        synchronized (done) { ok[0] = true; done[0] = true; done.notifyAll(); }
                    }
                    @Override public void onCancelled(
                            GestureDescription g) {
                        synchronized (done) { done[0] = true; done.notifyAll(); }
                    }
                }, null);
            if (!sent) return "{\"ok\":false,\"error\":\"dispatch refused "
                + "(canPerformGestures off?)\"}";
            synchronized (done) {
                long deadline = System.currentTimeMillis() + ms + 3000;
                while (!done[0] && System.currentTimeMillis() < deadline) {
                    done.wait(200);
                }
            }
            return "{\"ok\":" + ok[0] + ",\"kind\":\"" + kind + "\"}";
        } catch (Exception e) {
            return "{\"ok\":false,\"error\":\"" + e.getClass().getSimpleName() + "\"}";
        }
    }

    // ---------------------------------------------- fast screenshot
    // scrcpy/minicap lesson: encode on-device, ship only small data.
    // takeScreenshot -> downscale -> JPEG -> base64, one JSON line.
    // Full-res PNG over a relay link was ~40s; this is tens of KB.
    private String doShot(JSONObject req) {
        if (Build.VERSION.SDK_INT < 30)
            return "{\"ok\":false,\"error\":\"needs API 30+\"}";
        final double scale = Math.max(0.1, Math.min(1.0,
            req.optDouble("scale", 0.33)));
        final int quality = (int) Math.max(30, Math.min(95,
            req.optLong("quality", 65)));
        final Object[] result = new Object[2]; // bitmap, errorCode
        final boolean[] done = {false};
        try {
            takeScreenshot(Display.DEFAULT_DISPLAY,
                getMainExecutor(),
                new TakeScreenshotCallback() {
                    @Override public void onSuccess(ScreenshotResult r) {
                        try {
                            HardwareBuffer hb = r.getHardwareBuffer();
                            Bitmap bmp = Bitmap.wrapHardwareBuffer(
                                hb, r.getColorSpace());
                            synchronized (done) {
                                result[0] = bmp == null ? null
                                    : bmp.copy(Bitmap.Config.ARGB_8888, false);
                                done[0] = true; done.notifyAll();
                            }
                            hb.close();
                        } catch (Exception e) {
                            synchronized (done) {
                                result[1] = e.getClass().getSimpleName();
                                done[0] = true; done.notifyAll();
                            }
                        }
                    }
                    @Override public void onFailure(int code) {
                        synchronized (done) {
                            result[1] = "code " + code;
                            done[0] = true; done.notifyAll();
                        }
                    }
                });
        } catch (Exception e) {
            return "{\"ok\":false,\"error\":\""
                + e.getClass().getSimpleName() + "\"}";
        }
        synchronized (done) {
            long deadline = System.currentTimeMillis() + 8000;
            while (!done[0] && System.currentTimeMillis() < deadline) {
                try { done.wait(200); } catch (Exception ignored) { }
            }
        }
        if (result[0] == null)
            return "{\"ok\":false,\"error\":\"shot failed "
                + result[1] + "\"}";
        Bitmap bmp = (Bitmap) result[0];
        int w = Math.max(1, (int) (bmp.getWidth() * scale));
        int h = Math.max(1, (int) (bmp.getHeight() * scale));
        Bitmap small = Bitmap.createScaledBitmap(bmp, w, h, true);
        java.io.ByteArrayOutputStream bos =
            new java.io.ByteArrayOutputStream();
        small.compress(Bitmap.CompressFormat.JPEG, quality, bos);
        byte[] jpg = bos.toByteArray();
        return "{\"ok\":true,\"w\":" + w + ",\"h\":" + h
            + ",\"bytes\":" + jpg.length + ",\"jpg64\":\""
            + Base64.encodeToString(jpg, Base64.NO_WRAP) + "\"}";
    }

    private void writeLine(BufferedWriter out, String s) throws Exception {
        out.write(s);
        out.write("\n");
        out.flush();
    }
}
