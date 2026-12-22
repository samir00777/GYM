// Turns pose landmarks into the four posture angles. No camera, no page: only maths.
// Landmarks are MediaPipe's 33 points with x and y from 0 to 1 and y pointing down.

const NOSE = 0;
const LEFT = { ear: 7, shoulder: 11, hip: 23, knee: 25, ankle: 27 };
const RIGHT = { ear: 8, shoulder: 12, hip: 24, knee: 26, ankle: 28 };
const SURE = 0.5;

const degrees = (radians) => (radians * 180) / Math.PI;
const seen = (points, indexes) => indexes.every((index) => (points[index].visibility ?? 1) >= SURE);
const middle = (a, b) => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });

// x and y are fractions of a frame that is not square, so scale x to the same unit as y.
const scaled = (landmarks, aspect) => landmarks.map((point) => ({ ...point, x: point.x * aspect }));

// How wide the shoulders look compared with the length of the trunk: large from the
// front, small from the side.
function shoulderWidth(points) {
  const trunk = Math.abs(middle(points[LEFT.hip], points[RIGHT.hip]).y - middle(points[LEFT.shoulder], points[RIGHT.shoulder]).y);
  return trunk ? Math.abs(points[LEFT.shoulder].x - points[RIGHT.shoulder].x) / trunk : 0;
}

// Degrees a knee sits off the straight line from hip to ankle. Positive is inwards.
function kneeAngle(points, side, middleX) {
  const [hip, knee, ankle] = [points[side.hip], points[side.knee], points[side.ankle]];
  const thigh = Math.atan2(knee.x - hip.x, knee.y - hip.y);
  const shin = Math.atan2(ankle.x - knee.x, ankle.y - knee.y);
  const inwards = Math.sign(middleX - hip.x) || 1;
  return degrees(thigh - shin) * inwards;
}

// {angles} from a front view, or {hint} saying what to change.
export function measureFront(landmarks, aspect) {
  const needed = [LEFT, RIGHT].flatMap((side) => [side.shoulder, side.hip, side.knee, side.ankle]);
  if (!seen(landmarks, needed)) return { hint: "Step back until your whole body is in the picture, feet included." };
  const points = scaled(landmarks, aspect);
  if (shoulderWidth(points) < 0.4) return { hint: "Turn to face the camera." };
  const [left, right] = [points[LEFT.shoulder], points[RIGHT.shoulder]];
  const middleX = middle(points[LEFT.hip], points[RIGHT.hip]).x;
  const knees = [LEFT, RIGHT].map((side) => kneeAngle(points, side, middleX));
  return {
    angles: {
      shoulder_tilt_deg: degrees(Math.atan2(left.y - right.y, Math.abs(left.x - right.x))),
      knee_valgus_deg: Math.abs(knees[0]) >= Math.abs(knees[1]) ? knees[0] : knees[1],
    },
  };
}

// {angles} from a side view, or {hint}. Uses the side of the body nearest the camera.
export function measureSide(landmarks, aspect) {
  const sureness = (side) => Object.values(side).reduce((sum, index) => sum + (landmarks[index].visibility ?? 1), 0);
  const side = sureness(LEFT) >= sureness(RIGHT) ? LEFT : RIGHT;
  if (!seen(landmarks, [side.ear, side.shoulder, side.hip, side.knee])) {
    return { hint: "Step back until your head, hips and knees are in the picture." };
  }
  const points = scaled(landmarks, aspect);
  if (shoulderWidth(points) > 0.3) return { hint: "Turn until your side faces the camera, and look straight ahead." };
  const [ear, shoulder, hip, knee] = [points[side.ear], points[side.shoulder], points[side.hip], points[side.knee]];
  const forwards = Math.sign(points[NOSE].x - ear.x) || 1;
  // Lean of a body part from upright, positive when its upper end is in front.
  const lean = (upper, lower) => degrees(Math.atan2((upper.x - lower.x) * forwards, lower.y - upper.y));
  return {
    angles: {
      head_forward_deg: lean(ear, shoulder),
      pelvic_tilt_deg: lean(hip, knee) - lean(shoulder, hip),
    },
  };
}

export function median(values) {
  const sorted = [...values].sort((a, b) => a - b);
  const half = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[half] : (sorted[half - 1] + sorted[half]) / 2;
}
