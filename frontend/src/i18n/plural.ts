/** Plural forms of one word. Polish needs one / few / many (1 hotel, 2 hotele, 5 hoteli); English one / other. */
export interface PluralForms {
  one: string;
  few?: string;
  many?: string;
  other: string;
}

const rulesCache = new Map<string, Intl.PluralRules>();

export function plural(locale: string, count: number, forms: PluralForms): string {
  let rules = rulesCache.get(locale);
  if (!rules) {
    rules = new Intl.PluralRules(locale);
    rulesCache.set(locale, rules);
  }
  const category = rules.select(count);
  const word = (category in forms ? forms[category as keyof PluralForms] : undefined) ?? forms.other;
  return `${count} ${word}`;
}
