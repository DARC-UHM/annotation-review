/** Turns a value into JSON that's safe to put inside a single-quoted HTML attribute,
 *  e.g. data-anno='${jsonAttribute(localization)}'. Without this, an apostrophe in any text field (like "don't" in
 *  ID remarks) ends the attribute early and .data() gets a cut-off string instead of the object. The browser turns
 *  the escaped characters back when the attribute is read.
 *
 *  @param value Value to be serialized
 *  @return Escaped JSON (string)
 */
export const jsonAttribute = (value) => JSON.stringify(value)
    .replaceAll('&', '&amp;')
    .replaceAll("'", '&#39;');
