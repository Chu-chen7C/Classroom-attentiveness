# Enroll Contract Unification Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the face enrollment pipeline consistent and reliable: normalized bbox contract, ROI upload, enforce single-face+quality gates, invalidate classroom feature caches immediately, tighten security for `/face/detect`, remove feature fragments from responses, and deprecate `face_image_path` (always NULL).

**Architecture:** Frontend treats face boxes as normalized coordinates only and crops a face ROI from the video frame before uploading. Backend returns normalized boxes from `/api/face/detect`, requires auth+rate limit, enforces “exactly 1 face + quality thresholds” during enrollment, and invalidates the classroom students-features cache on enrollment/delete.

**Tech Stack:** Flask (Python), React + TypeScript (Vite), OpenCV, SQL Server.

---

## File map (create/modify)

**Backend**
- Modify: `backend/app/routes/face.py` (normalize bbox output, add auth + rate-limit, cache invalidation helper export)
- Modify: `backend/app/routes/student.py` (enrollment gate, stop saving images, set `face_image_path=NULL`, invalidate cache)
- Modify: `backend/app/services/face_service.py` (add helper(s) for detect+quality with bbox meta, or reuse existing quality function)
- Modify: `backend/app/config.py` (add configurable enroll thresholds + detect rate limit)
- Modify: `backend/app/__init__.py` (remove `/uploads` route if no longer needed for A; optional keep if used elsewhere)

**Frontend**
- Modify: `frontend/src/hooks/useFaceDetection.ts` (assume backend returns normalized boxes; keep compatibility)
- Modify: `frontend/src/hooks/useFaceRegistration.ts` (crop ROI from video based on normalized bbox, upload ROI images, keep overlay mapping)
- Optional modify: `frontend/src/pages/teacher/FaceRegister.tsx` (surface better error messages)

**Docs**
- Already added spec: `docs/superpowers/specs/2026-04-27-enroll-contract-design.md`
- Add/keep: this plan file

---

## Task 1: Backend `/api/face/detect` normalized bbox contract + auth + rate limit

**Files:**
- Modify: `classroom-attention-system/backend/app/routes/face.py`
- Modify: `classroom-attention-system/backend/app/config.py`
- (Optional) Modify: `classroom-attention-system/backend/app/utils/auth.py` (if new decorator needed)

- [ ] **Step 1: Add config knobs**

Add to `Config`:
- `FACE_DETECT_RATE_LIMIT_WINDOW_SEC` (default `10.0`)
- `FACE_DETECT_RATE_LIMIT_MAX` (default `10`)
- `FACE_DETECT_REQUIRE_TEACHER` (default `true`)

- [ ] **Step 2: Add in-memory token bucket**

Implement a simple per-key sliding window limiter in `face.py`:
- key = user id from token if available, else `request.remote_addr`
- keep `dict[key] = deque(timestamps)`; prune older than window; if len >= max → 429

- [ ] **Step 3: Protect `/detect`**

Add `@token_required` (and optionally `@teacher_required` based on `FACE_DETECT_REQUIRE_TEACHER`).

- [ ] **Step 4: Normalize response**

Assuming `detect_faces(image_data)` returns pixel boxes `{x,y,width,height}` relative to decoded image:
- compute `x_n = x / w_img`, etc.
- clamp to `[0,1]`
- return `normalized: true`, `imageWidth`, `imageHeight` (from decoded image shape) and normalized `faces`.

- [ ] **Step 5: Verify**

Run:
- `python -m py_compile classroom-attention-system/backend/app/routes/face.py classroom-attention-system/backend/app/config.py`
Expected: exit 0

Manual:
- Call `/api/face/detect` without auth → 401
- Call with auth repeatedly > limit → 429
- Inspect response bbox values are in 0..1

- [ ] **Step 6: Commit**

```bash
git add classroom-attention-system/backend/app/routes/face.py classroom-attention-system/backend/app/config.py
git commit -m "feat: secure and normalize face detect responses"
```

---

## Task 2: Cache invalidation helper + invalidate-on-write (enroll/delete)

**Files:**
- Modify: `classroom-attention-system/backend/app/routes/face.py`
- Modify: `classroom-attention-system/backend/app/routes/student.py`

- [ ] **Step 1: Export invalidation function**

In `face.py`, add:
- `def invalidate_students_cache(classroom_id: int | None):` clears `_students_cache` or deletes a key under lock.

- [ ] **Step 2: Call invalidation after successful enroll/delete**

In `student.py`:
- After DB transaction success, lookup `classroom_id` of student and call invalidation.

- [ ] **Step 3: Verify**

Run `python -m py_compile` for both files.
Manual: enroll/delete and immediately call monitoring analyze; verify new features visible (no 30s wait).

- [ ] **Step 4: Commit**

```bash
git add classroom-attention-system/backend/app/routes/face.py classroom-attention-system/backend/app/routes/student.py
git commit -m "fix: invalidate classroom feature cache on enroll/delete"
```

---

## Task 3: Enrollment gates (exactly 1 face + quality thresholds) and remove feature fragments from response

**Files:**
- Modify: `classroom-attention-system/backend/app/routes/student.py`
- Modify: `classroom-attention-system/backend/app/services/face_service.py`
- Modify: `classroom-attention-system/backend/app/config.py`

- [ ] **Step 1: Add enroll threshold configs**

Add to `Config`:
- `ENROLL_MIN_BLUR` (default `60.0`)
- `ENROLL_MIN_LIGHT` (default `45.0`)
- `ENROLL_MAX_LIGHT` (default `225.0`)
- `ENROLL_MIN_FACE_AREA_RATIO` (default `0.01`) (for ROI images; tuneable)
- `ENROLL_REQUIRE_SINGLE_FACE` (default `true`)

- [ ] **Step 2: Implement per-image gate**

In `student.py`, before feature extraction:
- decode image to `image_bgr`
- run face detector on the decoded image (reuse existing detector)
- reject if `count != 1`
- crop face ROI (optionally pad) for quality eval + feature extraction
- compute:
  - blur via Laplacian var
  - light via mean gray
  - area ratio from bbox vs image
- reject if thresholds not met with clear reason strings

Prefer calling a helper in `face_service.py` that returns:
`{ ok, reason, face_box_px, quality: {blur, light, area_ratio} }`

- [ ] **Step 3: Feature extraction from ROI**

Use existing `extract_face_features_from_roi(face_roi, image_bgr=None, face_bbox=None)` to avoid redundant detection.

- [ ] **Step 4: Response hardening**

Remove any `features` / `features[:10]` from enroll response.
Return:
- `message`
- `sampleCount`, `rejectedSamples`, `expandedImageCount`, and optional `qualitySummary`.

- [ ] **Step 5: face_image_path deprecation**

Set `face_image_path = NULL` on enroll success (always).
Ensure delete also sets it NULL.
Remove any image persist logic (no disk writes).

- [ ] **Step 6: Verify**

Run:
- `python -m py_compile ...`
Manual:
- Multi-person photo should fail with `multi_face`
- Very blurred/too dark should fail with reason
- Normal ROI should enroll successfully and not return feature fragments

- [ ] **Step 7: Commit**

```bash
git add classroom-attention-system/backend/app/routes/student.py classroom-attention-system/backend/app/services/face_service.py classroom-attention-system/backend/app/config.py
git commit -m "feat: enforce enrollment quality gate and deprecate face image paths"
```

---

## Task 4: Frontend ROI crop and upload

**Files:**
- Modify: `classroom-attention-system/frontend/src/hooks/useFaceRegistration.ts`
- (Optional) Modify: `classroom-attention-system/frontend/src/pages/teacher/FaceRegister.tsx`

- [ ] **Step 1: Implement `cropFaceRoiFromVideo()`**

Given `videoEl` and `NormalizedBBox`, compute pixel crop in the **video frame**:
- apply padding factor (e.g. 0.2)
- clamp to bounds
- draw to offscreen canvas
- resize to target size (e.g. max side 320)
- encode JPEG

- [ ] **Step 2: Use ROI for captures**

In `captureFrame()`:
- if last bbox exists, crop ROI and save ROI dataUrl as sample
- fallback to full frame if bbox missing (or fail)

- [ ] **Step 3: Build verification**

Run:
- `npm run build`
Expected: success

Manual:
- watch network payload sizes drop
- enroll latency decreases

- [ ] **Step 4: Commit**

```bash
git add classroom-attention-system/frontend/src/hooks/useFaceRegistration.ts
git commit -m "feat: upload face ROI samples for enrollment"
```

---

## Task 5: Remove `/uploads` serving (optional cleanup for A)

**Files:**
- Modify: `classroom-attention-system/backend/app/__init__.py`

- [ ] **Step 1: Remove `/uploads/<path>` route**

Since we no longer store images, this route is unnecessary unless other features rely on it.

- [ ] **Step 2: Verify**

Run: `python -m py_compile classroom-attention-system/backend/app/__init__.py`

- [ ] **Step 3: Commit**

```bash
git add classroom-attention-system/backend/app/__init__.py
git commit -m "chore: drop unused uploads route (enroll stores features only)"
```

---

## Task 6: End-to-end verification

- [ ] **Step 1: Backend unit smoke**

Run:
- `python classroom-attention-system/backend/run.py`
Expected: service boots.

- [ ] **Step 2: Frontend build smoke**

Run:
- `npm run build` in `classroom-attention-system/frontend`
Expected: success.

- [ ] **Step 3: Manual acceptance**

Checklist:
- detect requires auth + rate-limit works
- bbox normalized and overlay matches under resizing
- enrollment rejects multi-face/low-quality
- enrollment returns no feature fragments
- cache invalidation makes monitoring reflect changes immediately

---
