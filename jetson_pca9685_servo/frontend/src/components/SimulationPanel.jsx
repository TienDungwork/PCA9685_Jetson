import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import GUI from 'lil-gui';
import './SimulationPanel.css';

/*
 * Robot structure from photo (bottom → top at rest / 0°):
 *
 *   Base plate (flat, on table)
 *   └── CH0 servo (yaw, shaft UP)
 *       └── Turntable
 *           └── Shoulder bracket (tall vertical U-bracket, ~9cm)
 *               └── CH1 servo at TOP (shaft horizontal)
 *                   └── Upper arm / Link1 (~14cm, with metal rod)
 *                       └── CH2 servo (elbow, shaft horizontal)
 *                           └── Forearm / Link2 (~13cm)
 *                               └── CH3 servo (wrist roll, inline)
 *                                   └── Wrist section (~5cm)
 *                                       └── CH4 servo (wrist pitch)
 *                                           └── Gripper (CH5)
 *                                               └── TCP
 */

const DEG = Math.PI / 180;

/* ── Dimensions (1 unit = 1 cm) ───────────── */
const BASE_W = 8.4;
const BASE_D = 6.2;
const BASE_H = 2.4;
const TURNTABLE_R = 2.8;
const SHOULDER_H = 10.6;      // vertical offset from turntable to CH1 axis
const LINK1 = 13.8;           // upper arm effective length (CH1 -> CH2)
const LINK2 = 12.8;           // forearm effective length (CH2 -> CH3)
const LINK3 = 4.2;            // wrist section (CH3 -> CH4)
const FINGER_L = 4.6;
const BRACKET_GAP = 3.1;
const BRACKET_T = 0.35;
const SERVO_BODY = [4.1, 2.0, 3.7]; // MG996R approx w×h×d

/* ── Pre-stop pose (raw servo PWM degrees) ── */
const PRE_STOP = { CH0: 122, CH1: 100, CH2: 58, CH3: 92, CH4: 108, CH5: 84 };

/* ── Materials ────────────────────────────── */
function makeMats() {
  return {
    blk: new THREE.MeshStandardMaterial({ color: 0x2d2d2d, roughness: 0.5, metalness: 0.35 }),
    drk: new THREE.MeshStandardMaterial({ color: 0x333340, roughness: 0.45, metalness: 0.4 }),
    met: new THREE.MeshStandardMaterial({ color: 0xbbbbbb, roughness: 0.2, metalness: 0.85 }),
    jnt: new THREE.MeshStandardMaterial({ color: 0x4f6df5, roughness: 0.4, metalness: 0.5, emissive: 0x2244bb, emissiveIntensity: 0.25 }),
    grp: new THREE.MeshStandardMaterial({ color: 0x555555, roughness: 0.35, metalness: 0.6 }),
    tcp: new THREE.MeshStandardMaterial({ color: 0xff2244, roughness: 0.2, metalness: 0.6, emissive: 0xff0000, emissiveIntensity: 0.35 }),
  };
}

/* ── U-bracket: two side plates + bottom ──── */
function uBracket(width, height, gap, thick, mat) {
  const g = new THREE.Group();
  const sideGeo = new THREE.BoxGeometry(thick, height, width);
  const l = new THREE.Mesh(sideGeo, mat); l.position.x = -(gap / 2 + thick / 2); l.castShadow = true;
  const r = new THREE.Mesh(sideGeo, mat); r.position.x = (gap / 2 + thick / 2); r.castShadow = true;
  const bot = new THREE.Mesh(new THREE.BoxGeometry(gap + thick * 2, thick, width), mat);
  bot.position.y = -height / 2 + thick / 2; bot.castShadow = true;
  g.add(l, r, bot);
  return g;
}

/* ── Twin plate link with spacers + metal shaft ── */
function plateLink(length, width, gap, thick, mat, metMat, shaftR = 0.33) {
  const g = new THREE.Group();
  const sideGeo = new THREE.BoxGeometry(length, width, thick);
  const sideL = new THREE.Mesh(sideGeo, mat);
  sideL.position.z = -(gap / 2 + thick / 2);
  sideL.castShadow = true;
  const sideR = new THREE.Mesh(sideGeo, mat);
  sideR.position.z = (gap / 2 + thick / 2);
  sideR.castShadow = true;
  g.add(sideL, sideR);

  const spacerGeo = new THREE.BoxGeometry(0.45, width * 0.75, gap + thick * 2);
  const s1 = new THREE.Mesh(spacerGeo, mat);
  s1.position.x = -length * 0.4;
  s1.castShadow = true;
  const s2 = new THREE.Mesh(spacerGeo, mat);
  s2.position.x = length * 0.4;
  s2.castShadow = true;
  g.add(s1, s2);

  const shaft = new THREE.Mesh(new THREE.CylinderGeometry(shaftR, shaftR, length * 0.88, 20), metMat);
  shaft.rotation.z = Math.PI / 2;
  shaft.position.y = width * 0.05;
  shaft.castShadow = true;
  g.add(shaft);

  return g;
}

function jointHub(radius, mat) {
  const g = new THREE.Group();
  const core = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, 1.0, 20), mat);
  core.rotation.x = Math.PI / 2;
  core.castShadow = true;
  g.add(core);
  return g;
}

/* ── Servo motor body (MG996R-like) ────────── */
function servoBody(mat, metMat) {
  const g = new THREE.Group();
  const [w, h, d] = SERVO_BODY;
  const body = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
  body.castShadow = true; g.add(body);
  // shaft nub
  const shaft = new THREE.Mesh(new THREE.CylinderGeometry(0.3, 0.3, 0.6, 12), metMat);
  shaft.position.y = h / 2 + 0.3; g.add(shaft);
  const horn = new THREE.Mesh(new THREE.CylinderGeometry(0.72, 0.72, 0.18, 24), metMat);
  horn.position.y = h / 2 + 0.56;
  g.add(horn);
  // mounting tabs
  const tab = new THREE.Mesh(new THREE.BoxGeometry(w + 1, 0.2, 0.7), mat);
  g.add(tab);
  return g;
}

/* ══════════════════════════════════════════════
   Build robot — joint by joint matching photo
   ══════════════════════════════════════════════ */
function buildRobot(m) {
  const robot = new THREE.Group();

  // ─── 1. BASE ASSEMBLY ──────────────────────
  const base = new THREE.Mesh(new THREE.BoxGeometry(BASE_W, BASE_H, BASE_D), m.blk);
  base.position.y = BASE_H / 2; base.castShadow = true; base.receiveShadow = true;
  robot.add(base);

  const baseFoot = new THREE.Mesh(new THREE.BoxGeometry(6.2, 0.8, 4.6), m.blk);
  baseFoot.position.set(0, 0.4, 0);
  baseFoot.castShadow = true;
  robot.add(baseFoot);

  // Base servo (ch_0) visible on top — shaft points UP
  const baseServo = servoBody(m.drk, m.met);
  baseServo.rotation.x = Math.PI / 2;
  baseServo.position.set(1.6, BASE_H + 1.05, 0);
  robot.add(baseServo);

  // ─── 2. CH0 PIVOT — Base Yaw (rotate Y) ───
  const ch0 = new THREE.Group(); ch0.name = 'CH0';
  ch0.position.set(1.6, BASE_H + 1.95, 0);
  robot.add(ch0);

  // Turntable plate
  const turntable = new THREE.Mesh(new THREE.CylinderGeometry(TURNTABLE_R, TURNTABLE_R, 0.65, 28), m.blk);
  turntable.castShadow = true;
  ch0.add(turntable);

  // Shoulder tower: offset to left like photo
  const shoulderTower = uBracket(4.3, SHOULDER_H, BRACKET_GAP, BRACKET_T, m.blk);
  shoulderTower.position.set(-2.6, SHOULDER_H / 2 + 0.75, 0);
  shoulderTower.castShadow = true;
  ch0.add(shoulderTower);

  const shoulderBlock = new THREE.Mesh(new THREE.BoxGeometry(2.3, 2.0, 4.1), m.blk);
  shoulderBlock.position.set(-2.6, SHOULDER_H + 0.55, 0);
  shoulderBlock.castShadow = true;
  ch0.add(shoulderBlock);

  const shoulderAxis = new THREE.Mesh(new THREE.CylinderGeometry(0.44, 0.44, 4.4, 20), m.met);
  shoulderAxis.rotation.x = Math.PI / 2;
  shoulderAxis.position.set(-2.6, SHOULDER_H + 0.6, 0);
  shoulderAxis.castShadow = true;
  ch0.add(shoulderAxis);

  // CH1 servo on shoulder top
  const shoulderServo = servoBody(m.drk, m.met);
  shoulderServo.rotation.z = Math.PI / 2;
  shoulderServo.position.set(-2.6, SHOULDER_H + 0.6, 0);
  ch0.add(shoulderServo);

  const j1 = jointHub(0.74, m.jnt);
  j1.position.set(-2.6, SHOULDER_H + 0.6, 0);
  ch0.add(j1);

  // ─── 4. CH1 PIVOT — Shoulder pitch (rotate Z) ───
  const ch1 = new THREE.Group(); ch1.name = 'CH1';
  ch1.position.set(-2.6, SHOULDER_H + 0.6, 0);
  ch0.add(ch1);

  // Upper arm (double side plate + shaft)
  const link1 = plateLink(LINK1, 2.0, 2.8, BRACKET_T, m.blk, m.met, 0.47);
  link1.position.x = -LINK1 / 2 - 0.7;
  ch1.add(link1);

  const elbowBlock = new THREE.Mesh(new THREE.BoxGeometry(2.2, 1.9, 3.9), m.blk);
  elbowBlock.position.x = -LINK1 - 1.4;
  elbowBlock.castShadow = true;
  ch1.add(elbowBlock);

  const elbowServo = servoBody(m.drk, m.met);
  elbowServo.rotation.z = Math.PI / 2;
  elbowServo.position.x = -LINK1 - 1.4;
  ch1.add(elbowServo);

  const j2 = jointHub(0.67, m.jnt);
  j2.position.x = -LINK1 - 1.4;
  ch1.add(j2);

  // ─── 5. CH2 PIVOT — Elbow pitch (rotate Z) ───
  const ch2 = new THREE.Group(); ch2.name = 'CH2';
  ch2.position.x = -LINK1 - 1.4;
  ch1.add(ch2);

  const link2 = plateLink(LINK2, 1.8, 2.5, BRACKET_T, m.blk, m.met, 0.4);
  link2.position.x = -LINK2 / 2 - 0.6;
  ch2.add(link2);

  const wristRollBlock = new THREE.Mesh(new THREE.BoxGeometry(1.9, 1.7, 3.3), m.blk);
  wristRollBlock.position.x = -LINK2 - 1.0;
  wristRollBlock.castShadow = true;
  ch2.add(wristRollBlock);

  const wristRollServo = servoBody(m.drk, m.met);
  wristRollServo.scale.set(0.72, 0.72, 0.72);
  wristRollServo.rotation.y = Math.PI / 2;
  wristRollServo.position.x = -LINK2 - 1.0;
  ch2.add(wristRollServo);

  const j3 = jointHub(0.53, m.jnt);
  j3.position.x = -LINK2 - 1.0;
  ch2.add(j3);

  // ─── 6. CH3 PIVOT — Wrist Roll (rotate X) ───
  const ch3 = new THREE.Group(); ch3.name = 'CH3';
  ch3.position.x = -LINK2 - 1.0;
  ch2.add(ch3);

  const wristLink = plateLink(LINK3, 1.45, 1.9, BRACKET_T * 0.85, m.blk, m.met, 0.28);
  wristLink.position.x = -LINK3 / 2 - 0.35;
  ch3.add(wristLink);

  const wristPitchServo = servoBody(m.drk, m.met);
  wristPitchServo.scale.set(0.62, 0.62, 0.62);
  wristPitchServo.rotation.z = Math.PI / 2;
  wristPitchServo.position.x = -LINK3 - 0.8;
  ch3.add(wristPitchServo);

  // ─── 7. CH4 PIVOT — Wrist Pitch (rotate Z) ───
  const ch4 = new THREE.Group(); ch4.name = 'CH4';
  ch4.position.x = -LINK3 - 0.8;
  ch3.add(ch4);

  // Gripper mount plate
  const gripMount = new THREE.Mesh(new THREE.BoxGeometry(0.9, 2.2, 2.9), m.grp);
  gripMount.position.x = -0.55;
  gripMount.castShadow = true;
  ch4.add(gripMount);

  // ─── 8. GRIPPER (CH5) ──────────────────────
  const gripGroup = new THREE.Group(); gripGroup.name = 'Gripper';
  gripGroup.position.x = -1.05;
  ch4.add(gripGroup);

  const palm = new THREE.Mesh(new THREE.BoxGeometry(0.95, 2.4, 1.6), m.grp);
  palm.castShadow = true;
  gripGroup.add(palm);

  // Left finger
  const fingerL = new THREE.Group(); fingerL.name = 'FingerL';
  const fLBody = new THREE.Mesh(new THREE.BoxGeometry(0.35, FINGER_L, 0.7), m.grp);
  fLBody.position.y = FINGER_L * 0.42;
  fLBody.castShadow = true;
  const fLTip = new THREE.Mesh(new THREE.BoxGeometry(0.38, 1.2, 0.45), m.met);
  fLTip.position.set(0, FINGER_L * 0.9, 0.16);
  fingerL.add(fLBody, fLTip);
  fingerL.position.set(0, -0.25, -0.55);
  fingerL.rotation.x = 0.07;
  gripGroup.add(fingerL);

  // Right finger
  const fingerR = new THREE.Group(); fingerR.name = 'FingerR';
  const fRBody = new THREE.Mesh(new THREE.BoxGeometry(0.35, FINGER_L, 0.7), m.grp);
  fRBody.position.y = FINGER_L * 0.42;
  fRBody.castShadow = true;
  const fRTip = new THREE.Mesh(new THREE.BoxGeometry(0.38, 1.2, 0.45), m.met);
  fRTip.position.set(0, FINGER_L * 0.9, -0.16);
  fingerR.add(fRBody, fRTip);
  fingerR.position.set(0, -0.25, 0.55);
  fingerR.rotation.x = -0.07;
  gripGroup.add(fingerR);

  // TCP marker (front of gripper)
  const tcp = new THREE.Mesh(new THREE.SphereGeometry(0.45, 18, 18), m.tcp);
  tcp.name = 'TCP';
  tcp.position.set(-0.75, FINGER_L * 0.62, 0);
  gripGroup.add(tcp);

  return { robot, ch0, ch1, ch2, ch3, ch4, gripGroup, fingerL, fingerR, tcp };
}

/* ── Map raw servo angles (0-180°) → 3D rotations ── */
function applyAngles(p, a) {
  // CH0 — Base Yaw: 90° = center/forward → rotates around Y
  p.ch0.rotation.y = (a.CH0 - 90) * DEG;

  // CH1 — Shoulder pitch for horizontal-link geometry (center around 90°)
  p.ch1.rotation.z = -(a.CH1 - 90) * DEG;

  // CH2 — Elbow: higher value folds forearm inward
  p.ch2.rotation.z = (a.CH2 - 90) * DEG;

  // CH3 — Wrist Roll: rotates around local X (inline with forearm)
  p.ch3.rotation.x = (a.CH3 - 90) * DEG;

  // CH4 — Wrist Pitch: 90° = neutral, tilts gripper down when >90°
  p.ch4.rotation.z = (a.CH4 - 90) * DEG;

  // CH5 — Gripper: 0° = closed, 180° = full open
  const half = (a.CH5 / 180) * 0.78;
  p.fingerL.position.z = -(0.34 + half);
  p.fingerR.position.z = (0.34 + half);
}

/* ══════════════════════════════════════════════
   React Component
   ══════════════════════════════════════════════ */
export default function SimulationPanel() {
  const containerRef = useRef(null);
  const cleanupRef = useRef(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    // ── Scene ──
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x1a1a2e);
    scene.fog = new THREE.Fog(0x1a1a2e, 80, 160);

    // ── Camera ──
    const cam = new THREE.PerspectiveCamera(45, el.clientWidth / el.clientHeight, 0.1, 300);
    cam.position.set(30, 20, 26);
    cam.lookAt(-9, 9, 0);

    // ── Renderer ──
    const ren = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
    ren.setSize(el.clientWidth, el.clientHeight);
    ren.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    ren.shadowMap.enabled = true;
    ren.shadowMap.type = THREE.PCFSoftShadowMap;
    ren.toneMapping = THREE.ACESFilmicToneMapping;
    ren.toneMappingExposure = 1.3;
    el.appendChild(ren.domElement);

    // ── Controls ──
    const ctrl = new OrbitControls(cam, ren.domElement);
    ctrl.target.set(-10, 9, 0);
    ctrl.enableDamping = true; ctrl.dampingFactor = 0.08;
    ctrl.minDistance = 15; ctrl.maxDistance = 100;
    ctrl.update();

    // ── Lights ──
    scene.add(new THREE.AmbientLight(0x99aacc, 1.0));
    const sun = new THREE.DirectionalLight(0xffffff, 1.6);
    sun.position.set(25, 45, 30); sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    sun.shadow.camera.near = 1; sun.shadow.camera.far = 100;
    sun.shadow.camera.left = -30; sun.shadow.camera.right = 30;
    sun.shadow.camera.top = 55; sun.shadow.camera.bottom = -5;
    scene.add(sun);
    const fill = new THREE.DirectionalLight(0x6688cc, 0.4);
    fill.position.set(-15, 20, -15); scene.add(fill);
    scene.add(new THREE.DirectionalLight(0x4f6df5, 0.3).translateTo?.(-5, 5, -20) ||
      (() => { const l = new THREE.DirectionalLight(0x4f6df5, 0.3); l.position.set(-5, 5, -20); return l; })());

    // ── Ground ──
    scene.add(new THREE.GridHelper(80, 40, 0x2a2a4e, 0x22223a));
    const gnd = new THREE.Mesh(new THREE.PlaneGeometry(80, 80), new THREE.ShadowMaterial({ opacity: 0.25 }));
    gnd.rotation.x = -Math.PI / 2; gnd.position.y = -0.01; gnd.receiveShadow = true;
    scene.add(gnd);

    // ── Axes ──
    const ax = new THREE.AxesHelper(5); ax.position.set(-12, 0.01, -12); scene.add(ax);
    [['X', '#ff4444', [6, 0, 0]], ['Y', '#44ff44', [0, 6, 0]], ['Z', '#4488ff', [0, 0, 6]]].forEach(([t, c, p]) => {
      const cv = document.createElement('canvas'); cv.width = 64; cv.height = 64;
      const cx = cv.getContext('2d'); cx.fillStyle = c; cx.font = 'bold 48px sans-serif';
      cx.textAlign = 'center'; cx.textBaseline = 'middle'; cx.fillText(t, 32, 32);
      const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(cv), transparent: true }));
      sp.position.set(p[0] + ax.position.x, p[1], p[2] + ax.position.z); sp.scale.set(2, 2, 1); scene.add(sp);
    });

    // ── Build robot ──
    const mats = makeMats();
    const parts = buildRobot(mats);
    scene.add(parts.robot);

    // ── GUI ──
    const params = { ...PRE_STOP };
    const tcpD = { X: 0, Y: 0, Z: 0 };
    const angD = { CH0: '0', CH1: '0', CH2: '0', CH3: '0', CH4: '0', CH5: '0' };

    const gui = new GUI({ container: el, title: 'Servo Control' });
    gui.domElement.style.position = 'absolute';
    gui.domElement.style.top = '12px';
    gui.domElement.style.right = '12px';

    const kf = gui.addFolder('Kinematics');
    kf.add(params, 'CH0', 0, 180, 1).name('CH0 Base Yaw');
    kf.add(params, 'CH1', 0, 180, 1).name('CH1 Shoulder');
    kf.add(params, 'CH2', 0, 180, 1).name('CH2 Elbow');
    kf.add(params, 'CH3', 0, 180, 1).name('CH3 Wrist Roll');
    kf.add(params, 'CH4', 0, 180, 1).name('CH4 Wrist Pitch');
    kf.add(params, 'CH5', 0, 180, 1).name('CH5 Gripper');

    const tf = gui.addFolder('Live TCP Position');
    tf.add(tcpD, 'X').name('X:').listen().disable();
    tf.add(tcpD, 'Y').name('Y:').listen().disable();
    tf.add(tcpD, 'Z').name('Z:').listen().disable();

    const af = gui.addFolder('Servo Angles (Rad)');
    af.add(angD, 'CH0').name('CH0').listen().disable();
    af.add(angD, 'CH1').name('CH1').listen().disable();
    af.add(angD, 'CH2').name('CH2').listen().disable();
    af.add(angD, 'CH3').name('CH3').listen().disable();
    af.add(angD, 'CH4').name('CH4').listen().disable();
    af.add(angD, 'CH5').name('CH5').listen().disable();

    // ── Trail ──
    const trail = [], MAX_T = 500;
    const tGeo = new THREE.BufferGeometry();
    const tMat = new THREE.LineBasicMaterial({ color: 0xff4466, transparent: true, opacity: 0.45 });
    scene.add(new THREE.Line(tGeo, tMat));

    // ── Resize ──
    const onResize = () => { cam.aspect = el.clientWidth / el.clientHeight; cam.updateProjectionMatrix(); ren.setSize(el.clientWidth, el.clientHeight); };
    window.addEventListener('resize', onResize);

    // ── Animate ──
    let aid, fc = 0;
    const wPos = new THREE.Vector3();
    (function loop() {
      aid = requestAnimationFrame(loop);
      applyAngles(parts, params);
      scene.updateMatrixWorld(true);
      parts.tcp.getWorldPosition(wPos);
      tcpD.X = +wPos.x.toFixed(6); tcpD.Y = +wPos.y.toFixed(6); tcpD.Z = +wPos.z.toFixed(6);
      for (const k of ['CH0','CH1','CH2','CH3','CH4','CH5']) angD[k] = (params[k] * DEG).toFixed(4);
      if (++fc % 3 === 0) { trail.push(wPos.clone()); if (trail.length > MAX_T) trail.shift(); tGeo.setFromPoints(trail); }
      ctrl.update(); ren.render(scene, cam);
    })();

    // ── Cleanup ──
    cleanupRef.current = () => {
      cancelAnimationFrame(aid); window.removeEventListener('resize', onResize);
      gui.destroy(); ctrl.dispose(); ren.dispose();
      if (ren.domElement.parentNode) ren.domElement.parentNode.removeChild(ren.domElement);
      scene.traverse(o => { o.geometry?.dispose(); if (o.material) [].concat(o.material).forEach(m => m.dispose()); });
      tGeo.dispose(); tMat.dispose();
    };
    return () => cleanupRef.current?.();
  }, []);

  return <div className="simulation-panel" ref={containerRef} id="simulation-view" />;
}
