# 03 – Kinematics

The robot is a **planar five-bar linkage**. Two motors are fixed on the x-axis. Each
drives a 2-link arm, and the two arms meet at the pen tip **M**.

```
                    M (x_m, y_m)  ← pen / end effector
                   / \
               l2 /   \ l4
                 /     \
              A ●       ● C        A, C = elbows (passive joints)
                 \     /
               l1 \   / l3
                   \ /
   motor 1 →  O ●───────● B  ← motor 2
            (0,0)   l5   (l5, 0)
```

| Symbol | Code | Meaning | Default [mm] |
|--------|------|---------|--------------|
| l1 | `lengths[0]` | O→A, driven by motor 1 | 100 |
| l2 | `lengths[1]` | A→M | 100 |
| l3 | `lengths[2]` | B→C, driven by motor 2 | 100 |
| l4 | `lengths[3]` | C→M | 100 |
| l5 | `lengths[4]` | O→B, motor spacing | 50 |

The lengths come from `RobotConfig.lengths` (`0_Settings/settings.yaml` → `robot.lengths`). All five must be positive.

## Angle convention

- All angles are **absolute** (measured from the +x axis, counter-clockwise), in **radians**.
- `_internal_angles = [φ1, φ2, φ3, φ4]` are the directions of links l1, l2, l3, l4.
- **Motor angles** are `(φ1, φ3)`, returned by `Robot.get_motor_angles()`. Angle 0 = arm along +X.
- Angles are normalised to `[0, 2π)` with `% math.tau`. A value a rounding error below 2π
  becomes 0 (`_normalize_angle`). There is no other rounding.

## Inverse kinematics: pen tip → angles

Code: `Robot._solve()` in `src/mechanics/robot.py`. It is a pure function: it returns
`(end_point, angles)` and does not touch the robot.

**Left arm**, with r = |M|, γ = atan2(y_m, x_m):

- α = angle at O in triangle (O, A, M) = `law_of_cosine_angle(l2, l1, r)`
- β = angle at M = `law_of_cosine_angle(l1, l2, r)`
- **φ1 = γ + α**: elbow A sits on the **left/outer** side
- φ2 = γ − β

**Right arm**, with M' = M − (l5, 0), r' = |M'|, γ' = atan2(M'):

- **φ3 = γ' − α'**: elbow C sits on the **right/outer** side
- φ4 = γ' + β'

This is the "elbows-out" (Λ-shaped) configuration. Flipping the sign of α or α' gives
one of the other 3 solutions.

If the point is out of reach, `law_of_cosine_angle` raises `ValueError`.
`set_end_point()` calls `_solve()` first and only commits the result if it succeeds, so **a failed
call never changes the robot's state**.

## Forward kinematics: motor angles → pen tip

Code: `Robot.set_motor_angles(angle_1, angle_2)` → `_calculate_end_point` → `set_end_point`.

- A = (l1·cos φ1, l1·sin φ1), C = (l5 + l3·cos φ3, l3·sin φ3)
- M is one of the **two** intersections of circle(A, l2) and circle(C, l4): pen "above" or
  "below" the line A→C. These are the two *assembly modes* of the five-bar.
- A candidate is **valid** if IK (elbows-out) gives back the same motor angles, within
  `FK_ANGLE_TOLERANCE` = 1e-4 rad (one microstep ≈ 6.5e-4 rad).
- If **both** are valid, the one **nearest the current pen position** wins. The real mechanism
  moves continuously and can't jump between assembly modes.
- If none is valid, the angles need an elbow folded inwards (another working mode), and
  `ValueError` is raised with the state unchanged. Example: φ1 = φ3 = 0.5 rad.
- Passing `None` for a motor keeps its current angle.

FK(IK(M)) == M holds for every reachable point (tested on a 5 mm grid for two geometries).
The old rule ("always the higher y") was wrong for ~25 % of points near and below the
motors (B-08).

### Numerical robustness

At the inner edge of the workspace an arm is fully folded (|M| = |l1 − l2|), and the triangle
in the law of cosines collapses to a line. A point computed back from angles can land
1e-14 mm on the wrong side of that edge. So `law_of_cosine_angle` allows a relative slack
of 1e-9 (`TRIANGLE_TOLERANCE`) and clamps the `acos` argument to [-1, 1].

## Drawing points

`Robot.get_points()` returns `(O, A, M_left, B, C, M_right)`. If the two arm tips are more
than 1e-6 mm apart, it logs a warning. Tests check this never happens.

## Workspace

- The GUI shades the **exact reachable area**: |l1−l2| ≤ |M| ≤ l1+l2 and |l3−l4| ≤ |M−B| ≤ l3+l4,
  the intersection of two annuli (`src/gui/canvas/workspace.py`).
- `Robot.get_limits(samples=720)` traces the **singular boundary**, where l2 and l4 are
  collinear. For φ1 sampled over a full turn:
  1. A = (l1 cos φ1, l1 sin φ1)
  2. C = the upper intersection of circle(A, l2+l4) and circle(B, l3)
  3. M = A + l2/(l2+l4) · (C − A), i.e. on segment A→C at distance l2 from A

  This is correct for any l2, l4. The old code used the midpoint, which was right only for l2 == l4.
  The result is a list of polylines. The curve breaks where no solution exists, and it is
  joined across φ1 = 0/2π.
- Not modelled: collisions between links, motor angle limits, and the solution branch
  flipping when the arms pass through a singular pose.

## Motor units

`settings.yaml → motor` holds `steps_per_rev` (200), `microstepping` (16) and `gear_ratio`
(3.75, still to be measured). `MotorUnits` converts
`steps = φ / 2π · steps_per_rev · microstepping · gear_ratio` (12000 steps per arm turn).
