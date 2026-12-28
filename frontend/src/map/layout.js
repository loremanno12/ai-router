export const MARGIN = { top: 28, right: 20, bottom: 26, left: 34 };
const FREE_LANE = 40; // room on the left for the models that cost nothing: zero has no place on a log scale
const COLUMN_ROOM = 46; // between the labels under the map
const WORTH_A_NAME = 40; // ability: the weakest models are only dots
export const NAME_SIZE = { perLetter: 6.6, perBoldLetter: 7.5, height: 18 };

/** Positions in pixels: cost on a logarithmic scale, ability on a plain one. */
export function draw(models, { width, height }) {
  const costs = models.map((model) => model.cost_usd).filter((cost) => cost > 0);
  const [low, high] = costs.length ? [Math.log10(Math.min(...costs)), Math.log10(Math.max(...costs))] : [-4, 0];
  const start = MARGIN.left + (costs.length < models.length ? FREE_LANE : 8);
  const end = width - MARGIN.right - 8;
  const toX = (cost) =>
    cost > 0 ? start + ((Math.log10(cost) - low) / (high - low || 1)) * (end - start) : MARGIN.left + 14;

  // Same scale as the ability card, including the least capable and free models.
  const toY = (ability) => MARGIN.top + (1 - ability / 100) * (height - MARGIN.top - MARGIN.bottom);

  const dots = models.map((model) => ({ ...model, x: toX(model.cost_usd), y: toY(model.ability) }));
  const best = findBestValue(dots);

  const columns = [];
  if (costs.length < models.length) columns.push({ cost: 0, x: toX(0) });
  for (let power = Math.ceil(low); power <= Math.floor(high); power += 1) {
    const x = toX(10 ** power);
    if (!columns.length || x - columns.at(-1).x >= COLUMN_ROOM) columns.push({ cost: 10 ** power, x });
  }
  const step = height > 260 ? 20 : 50;
  const rows = [];
  for (let value = 0; value <= 100; value += step) rows.push({ value, y: toY(value) });

  return {
    dots,
    rows,
    columns,
    toY,
    names: nameBestValue(best, width),
    frontier: best.map(({ x, y }) => `${x},${y}`).join(" "),
  };
}

/** The models nobody beats: no other is both cheaper and more capable. */
function findBestValue(dots) {
  const ordered = [...dots].sort((a, b) => a.cost_usd - b.cost_usd || b.ability - a.ability);
  const best = [];
  for (const dot of ordered) {
    if (!best.length || dot.ability > best.at(-1).ability) best.push(dot);
  }
  return best;
}

/** Up and to the left of the best models there is nothing: their names go there, if they fit. */
export function placeName(dot, fullName, width, perLetter = NAME_SIZE.perLetter) {
  const room = Math.floor((width - MARGIN.left) / perLetter);
  const name = fullName.length > room ? `${fullName.slice(0, room - 1).trimEnd()}…` : fullName;
  const length = name.length * perLetter;
  const isLeft = dot.x - 10 - length > MARGIN.left;
  const x = isLeft ? dot.x - 10 : Math.min(dot.x + 10, width - length);
  return { id: dot.id, name, isLeft, x, y: dot.y - 10, from: isLeft ? x - length : x, to: isLeft ? x : x + length };
}

/** Each model once, without its reasoning level, starting from the most capable. */
function nameBestValue(best, width) {
  const placed = [];
  for (const dot of best.filter(({ ability }) => ability >= WORTH_A_NAME).reverse()) {
    const name = dot.model.replace(/\s*\([^)]*\)$/, "");
    const label = placeName(dot, name, width);
    const isFree = placed.every(
      (other) =>
        other.name !== name &&
        (label.from > other.to || label.to < other.from || Math.abs(label.y - other.y) > NAME_SIZE.height)
    );
    if (isFree) placed.push(label);
  }
  return placed;
}
