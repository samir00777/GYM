// Posture check: runs MediaPipe Pose in the browser and fills four angles into the form.
// No frame leaves the device. Nothing is downloaded before the person presses Start.
import { measureFront, measureSide, median } from "./assessments-posture-angles.js";

const box = document.getElementById("posture-camera");
const form = document.getElementById("posture-form");
const find = (name) => box.querySelector(`[data-${name}]`);
const [consentBox, startButton, stage, step, progress, status] =
  ["consent", "start", "stage", "step", "progress", "status"].map(find);
const agree = document.getElementById("posture-consent");
const video = box.querySelector("video");
const canvas = box.querySelector("canvas");
const source = form.elements.source;

const FRAMES = 40;
const VIEWS = [
  { title: "Front view: face the camera and stand as you normally do", measure: measureFront },
  { title: "Side view: turn to your side and look straight ahead", measure: measureSide },
];
const BONES = [[11, 12], [23, 24], [11, 23], [12, 24], [23, 25], [25, 27], [24, 26], [26, 28], [7, 11], [8, 12]];

let run = 0;
let landmarker = null;

const say = (text) => { status.textContent = text; };

function showProgress(share) {
  const percent = Math.round(share * 100);
  progress.setAttribute("aria-valuenow", percent);
  progress.firstElementChild.style.width = `${percent}%`;
}

function stop(message) {
  run += 1;
  video.srcObject?.getTracks().forEach((track) => track.stop());
  video.srcObject = null;
  stage.hidden = true;
  consentBox.hidden = false;
  startButton.disabled = !agree.checked;
  if (message) say(message);
}

function cameraProblem(error) {
  const hand = "You can still type the angles in the form.";
  switch (error?.name) {
    case "NotAllowedError": return `The camera is blocked. Allow it for this site in your browser settings and press Start again. ${hand}`;
    case "NotFoundError":
    case "OverconstrainedError": return `No camera was found on this device. ${hand}`;
    case "NotReadableError": return `Another app is using the camera. Close it and press Start again. ${hand}`;
    default: return `The camera did not start. ${hand}`;
  }
}

async function openCamera() {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: false,
    video: { facingMode: "user", width: { ideal: 1280 }, height: { ideal: 720 } },
  });
  video.srcObject = stream;
  await video.play();
}

async function loadLandmarker() {
  if (landmarker) return;
  const { FilesetResolver, PoseLandmarker } = await import(`${box.dataset.library}/vision_bundle.mjs`);
  const files = await FilesetResolver.forVisionTasks(`${box.dataset.library}/wasm`);
  landmarker = await PoseLandmarker.createFromOptions(files, {
    baseOptions: { modelAssetPath: box.dataset.model },
    runningMode: "VIDEO",
    numPoses: 1,
  });
}

function draw(points) {
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  const pen = canvas.getContext("2d");
  if (!points) return;
  const colours = getComputedStyle(document.documentElement);
  pen.lineWidth = Math.max(3, canvas.width / 240);
  pen.strokeStyle = colours.getPropertyValue("--gf-primary");
  pen.fillStyle = colours.getPropertyValue("--gf-secondary");
  const at = (index) => [points[index].x * canvas.width, points[index].y * canvas.height];
  BONES.forEach(([from, to]) => {
    pen.beginPath();
    pen.moveTo(...at(from));
    pen.lineTo(...at(to));
    pen.stroke();
  });
  new Set(BONES.flat()).forEach((index) => {
    pen.beginPath();
    pen.arc(...at(index), pen.lineWidth * 1.5, 0, 2 * Math.PI);
    pen.fill();
  });
}

const nextFrame = () => new Promise(requestAnimationFrame);

// Collects FRAMES good frames of one view and returns the median of each angle.
async function measureView(view, isCurrent) {
  const samples = {};
  let count = 0;
  let lastTime = -1;
  let lastHint = "";
  step.textContent = view.title;
  showProgress(0);
  while (count < FRAMES) {
    await nextFrame();
    if (!isCurrent()) return null;
    if (video.currentTime === lastTime || !video.videoWidth) continue;
    lastTime = video.currentTime;
    const points = landmarker.detectForVideo(video, performance.now()).landmarks[0];
    draw(points);
    const result = points
      ? view.measure(points, video.videoWidth / video.videoHeight)
      : { hint: "Nobody is in the picture yet." };
    if (result.angles) {
      count += 1;
      Object.entries(result.angles).forEach(([name, value]) => (samples[name] ??= []).push(value));
      showProgress(count / FRAMES);
    }
    const hint = result.hint ?? "Hold still.";
    if (hint !== lastHint) say(hint);
    lastHint = hint;
  }
  return Object.fromEntries(Object.entries(samples).map(([name, values]) => [name, median(values)]));
}

async function start() {
  if (!navigator.mediaDevices?.getUserMedia) {
    say("This browser cannot open the camera here. It needs a secure (https) address. You can still type the angles in the form.");
    return;
  }
  run += 1;
  const mine = run;
  const isCurrent = () => mine === run;
  startButton.disabled = true;
  say("Waiting for the camera. Your browser may ask for permission.");
  try {
    await openCamera();
  } catch (error) {
    if (isCurrent()) stop(cameraProblem(error));
    return;
  }
  if (!isCurrent()) return stop();
  consentBox.hidden = true;
  stage.hidden = false;
  step.textContent = "Getting ready";
  showProgress(0);
  say("Loading the pose software. The first time can take a minute.");
  try {
    await loadLandmarker();
  } catch {
    if (isCurrent()) {
      stop(navigator.onLine
        ? "The pose software did not load. Check your connection and press Start again, or type the angles in the form."
        : "You are offline, and the pose software has to be downloaded. Connect and press Start again, or type the angles in the form.");
    }
    return;
  }
  const angles = {};
  try {
    for (const view of VIEWS) {
      const measured = await measureView(view, isCurrent);
      if (!measured) return;
      Object.assign(angles, measured);
      window.gainz?.toast(view === VIEWS[0] ? "Front view done. Now turn to your side." : "Side view done.");
    }
  } catch {
    if (isCurrent()) stop("The measurement stopped because of an error. Press Start to try again, or type the angles in the form.");
    return;
  }
  Object.entries(angles).forEach(([name, value]) => { form.elements[name].value = value.toFixed(1); });
  source.value = "CAMERA";
  stop("Done, and the camera is off. Check the four angles and press Save result.");
  form.scrollIntoView({ behavior: window.gainz?.reducedMotion ? "auto" : "smooth", block: "center" });
  form.querySelector("button.btn-primary").focus({ preventScroll: true });
}

agree.addEventListener("change", () => { startButton.disabled = !agree.checked; });
startButton.disabled = !agree.checked;
startButton.addEventListener("click", start);
find("stop").addEventListener("click", () => stop("The camera is off."));
addEventListener("pagehide", () => stop());
form.addEventListener("input", (event) => {
  if (event.target.name?.endsWith("_deg")) source.value = "MANUAL";
});
