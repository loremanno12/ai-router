/** A part in square brackets still to be filled in, like [name of the place]. [8, 7, 9] is data, not a blank. */
export const BLANK = /\[(?=[^\]\n]*\p{L}{2})[^\]\n]{3,}\]/u;
