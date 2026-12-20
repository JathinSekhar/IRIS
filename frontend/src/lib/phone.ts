/** True when the text holds enough digits to call or text: the phone and emergency-contact fields must be reachable. */
export const hasNumber = (v: string) => (v.match(/\d/g) ?? []).length >= 7
