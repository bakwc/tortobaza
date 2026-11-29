const WEIGHT_GROUP_NAMES = new Set(["weight", "size", "вес", "размер"]);

export function isWeightOptionGroup(names: string[]): boolean {
  return names.some((name) => WEIGHT_GROUP_NAMES.has(name.trim().toLowerCase()));
}
