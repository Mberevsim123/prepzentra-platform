import type { Region } from "@/lib/api/types";

/** Codes match the backend's State enum (users.state_of_origin, jobs.state). */
export const NIGERIAN_STATES: { code: string; name: string }[] = [
  ["ABIA", "Abia"], ["ADAMAWA", "Adamawa"], ["AKWA_IBOM", "Akwa Ibom"], ["ANAMBRA", "Anambra"], ["BAUCHI", "Bauchi"],
  ["BAYELSA", "Bayelsa"], ["BENUE", "Benue"], ["BORNO", "Borno"], ["CROSS_RIVER", "Cross River"], ["DELTA", "Delta"],
  ["EBONYI", "Ebonyi"], ["EDO", "Edo"], ["EKITI", "Ekiti"], ["ENUGU", "Enugu"], ["FCT", "FCT — Abuja"], ["GOMBE", "Gombe"],
  ["IMO", "Imo"], ["JIGAWA", "Jigawa"], ["KADUNA", "Kaduna"], ["KANO", "Kano"], ["KATSINA", "Katsina"], ["KEBBI", "Kebbi"],
  ["KOGI", "Kogi"], ["KWARA", "Kwara"], ["LAGOS", "Lagos"], ["NASARAWA", "Nasarawa"], ["NIGER", "Niger"], ["OGUN", "Ogun"],
  ["ONDO", "Ondo"], ["OSUN", "Osun"], ["OYO", "Oyo"], ["PLATEAU", "Plateau"], ["RIVERS", "Rivers"], ["SOKOTO", "Sokoto"],
  ["TARABA", "Taraba"], ["YOBE", "Yobe"], ["ZAMFARA", "Zamfara"],
].map(([code, name]) => ({ code: code!, name: name! }));

export const REGIONS: { code: Region; name: string }[] = [
  { code: "NORTH_CENTRAL", name: "North Central" },
  { code: "NORTH_EAST", name: "North East" },
  { code: "NORTH_WEST", name: "North West" },
  { code: "SOUTH_EAST", name: "South East" },
  { code: "SOUTH_SOUTH", name: "South South" },
  { code: "SOUTH_WEST", name: "South West" },
];

export const stateName = (code: string | null | undefined): string | null =>
  NIGERIAN_STATES.find((s) => s.code === code)?.name ?? null;
