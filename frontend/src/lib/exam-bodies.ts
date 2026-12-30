import type { SlideLogo } from "@/components/shared/logo-slider";

/**
 * Logos of the employers, schools, test publishers and exam bodies each exam tile prepares for, shown one at a time
 * in a sliding loop. Served from our own origin (sources in docs/exam-body-logos.md); the section states that
 * PrepZentra is independent and not affiliated with any of them.
 */
export const EXAM_BODIES: Record<string, SlideLogo[]> = {
  aptitude: [{ src: "/exam-bodies/dragnet.webp", name: "Dragnet" }, { src: "/exam-bodies/testgorilla.webp", name: "TestGorilla" }, { src: "/exam-bodies/saville.webp", name: "Saville Assessment" }, { src: "/exam-bodies/kenexa.webp", name: "Kenexa" }],
  scholarships: [{ src: "/exam-bodies/chevening.webp", name: "Chevening" }, { src: "/exam-bodies/shell.webp", name: "Shell" }, { src: "/exam-bodies/chevron.webp", name: "Chevron" }, { src: "/exam-bodies/nnpc.webp", name: "NNPC" }],
  nursing: [{ src: "/exam-bodies/luth.webp", name: "Lagos University Teaching Hospital" }, { src: "/exam-bodies/lasuth.webp", name: "Lagos State University Teaching Hospital" }],
  civil: [{ src: "/exam-bodies/fcsc.webp", name: "Federal Civil Service Commission" }, { src: "/exam-bodies/fcc.webp", name: "Federal Character Commission" }, { src: "/exam-bodies/nis.webp", name: "Nigeria Immigration Service" }, { src: "/exam-bodies/ncs.webp", name: "Nigeria Customs Service" }, { src: "/exam-bodies/cbn.webp", name: "Central Bank of Nigeria" }, { src: "/exam-bodies/npf.webp", name: "Nigeria Police Force" }],
  jamb: [{ src: "/exam-bodies/jamb.webp", name: "JAMB" }],
  waec: [{ src: "/exam-bodies/waec.webp", name: "WAEC" }],
  updates: [{ src: "/exam-bodies/mtn.webp", name: "MTN" }, { src: "/exam-bodies/access.webp", name: "Access Bank" }, { src: "/exam-bodies/gtco.webp", name: "GTCO" }, { src: "/exam-bodies/nestle.webp", name: "Nestlé" }, { src: "/exam-bodies/unilever.webp", name: "Unilever" }],
};

/** Every exam-body logo file shipped with the site (public/exam-bodies), for the admin media library. */
export const SITE_LOGOS: SlideLogo[] = [
  ...new Map(
    Object.values(EXAM_BODIES).flat().map((l) => [l.src, l]),
  ).values(),
].sort((a, b) => a.name.localeCompare(b.name));
