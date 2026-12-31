import {
  Atom, Banknote, BookOpen, BookText, Calculator, ChartNoAxesCombined, Church, Dna, FlaskConical, Globe2, HeartPulse, Landmark,
  Languages, Laptop, MoonStar, Music, Palette, ScrollText, Shirt, Sprout, Store, Utensils, Wrench, type LucideIcon,
} from "lucide-react";

/** First match wins, so the more particular words come first. */
const ICONS: [RegExp, LucideIcon][] = [
  [/further math|math/i, Calculator], [/literature/i, BookText], [/english|french|arabic|hausa|igbo|yoruba|language/i, Languages],
  [/health/i, HeartPulse], [/physics/i, Atom], [/chemistry/i, FlaskConical], [/biology/i, Dna], [/agric|animal|fisher|crop/i, Sprout],
  [/computer|data/i, Laptop], [/account|book.?keeping/i, Banknote], [/econom/i, ChartNoAxesCombined], [/commerce|marketing|office|store/i, Store],
  [/christian/i, Church], [/islam/i, MoonStar], [/government|civic/i, Landmark], [/history/i, ScrollText], [/geography|tourism/i, Globe2],
  [/food|catering|home/i, Utensils], [/cloth|garment|fashion|cosmet|dye/i, Shirt], [/music/i, Music], [/\bart|visual/i, Palette],
  [/repair|metal|wood|electr|build|drawing|install|construct|mechan|print/i, Wrench],
];

export function SubjectIcon({ name }: { name: string }) {
  const Icon = ICONS.find(([words]) => words.test(name))?.[1] ?? BookOpen;
  return (
    <span className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-navy-50 text-emerald-700" aria-hidden>
      <Icon className="size-6" strokeWidth={1.9} />
    </span>
  );
}
