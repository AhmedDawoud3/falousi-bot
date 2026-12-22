import type { EntryKind } from "@/types/domain";

export const KINDS: EntryKind[] = [
  "free",
  "fixed",
  "goal",
  "refund",
  "income",
  "transfer",
  "to_person",
  "from_person",
];
export { EditEntrySheet, type EditEntrySheetProps } from "./EditEntrySheet";
export { EntryFormSheet, type EntryFormSheetProps } from "./EntryFormSheet";
