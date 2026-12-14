import { ImageResponse } from "next/og";

/** Default social-share card (WhatsApp, X, Facebook, LinkedIn) for pages without their own image. */
export const alt = "PrepZentra — exam preparation materials and recruitment updates for Nigerian candidates";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function Image() {
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%", height: "100%", display: "flex", flexDirection: "column", justifyContent: "space-between",
          padding: "72px 80px", background: "linear-gradient(135deg, #0a1528 0%, #172a4b 100%)", color: "#ffffff",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 20 }}>
          <div style={{ width: 72, height: 72, borderRadius: 18, background: "#ffffff", display: "flex", alignItems: "center",
                        justifyContent: "center", color: "#0f1f3a", fontSize: 44, fontWeight: 800 }}>P</div>
          <div style={{ display: "flex", fontSize: 44, fontWeight: 700 }}>
            Prep<span style={{ color: "#6ee7b7" }}>Zentra</span>
          </div>
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
          <div style={{ fontSize: 68, fontWeight: 800, lineHeight: 1.1 }}>Study smarter. Walk in ready.</div>
          <div style={{ fontSize: 32, color: "#c3d0e4", lineHeight: 1.35 }}>
            School of Nursing entrance and job aptitude-test packs with free previews, plus free recruitment updates.
          </div>
        </div>
        <div style={{ display: "flex", gap: 16 }}>
          {["Free previews", "Secure Paystack checkout", "Download when ready"].map((t) => (
            <div key={t} style={{ display: "flex", padding: "10px 22px", borderRadius: 999, background: "#ffbe3d", color: "#0a1528",
                                  fontSize: 26, fontWeight: 700 }}>{t}</div>
          ))}
        </div>
      </div>
    ),
    { ...size },
  );
}
