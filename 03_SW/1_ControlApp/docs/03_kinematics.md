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

| Symbol | Code (`src`) | Meaning | Default [mm] |
|--------|--------------|---------|--------------|
| l1 | `LENGTHS[0]` | O→A, driven by motor 1 | 100 |
| l2 | `LENGTHS[1]` | A→M | 100 |
| l3 | `LENGTHS[2]` | B→C, driven by motor 2 | 100 |
| l4 | `LENGTHS[3]` | C→M | 100 |
| l5 | `LENGTHS[4]` | O→B, motor spacing | 50 |

## Angle convention

- All angles are **absolute** (measured from the +x axis, counter-clockwise), in **radians**.
- `_internal_angles = [φ1, φ2, φ3, φ4]` are the directions of links l1, l2, l3, l4.
- **Motor angles** are `(φ1, φ3)`, returned by `Robot.get_motor_angles()`.
- Angles are normalised to `[0, 2π)`. The code uses `% 6.28`, which only approximates 2π (see B-03).

## Inverse kinematics: pen tip → angles

Code: `Robot._recalculate()` in `src/mechanics/robot.py`.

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

If the point is out of reach (r > l1+l2, or r' > l3+l4, or too close to the base),
`law_of_cosine_angle` raises `ValueError("Triangle inequality is not met")`.

After computing, the code (a) **snaps every angle with |φ| < 0.05 rad to 0** and
(b) wraps it with `% 6.28`. Step (a) is a bug: it moves the drawn arm by up to **~7.9 mm**
(measured, B-02).

## Forward kinematics: motor angles → pen tip

Code: `Robot.set_motor_angles(angle_1, angle_2)` → `_calculate_end_point`.

- A = (l1·cos φ1, l1·sin φ1), C = (l5 + l3·cos φ3, l3·sin φ3)
- M = the intersection of circle(A, l2) and circle(C, l4). The **higher-y** solution is chosen
  (`mixins.find_circle_intersections`).
- IK then runs again to fill in φ2 and φ4.

A round trip was checked: FK(IK(25, 150)) = (25.0, 150.0).

## Drawing points

`Robot.get_points()` returns `(O, A, M_left, B, C, M_right)`. It logs a warning when
the two arm tips `M_left` and `M_right` differ by more than 1e-8 mm². With correct IK the
two tips always coincide, so any warning comes from the angle snapping (B-02).

## Workspace

- The dashed circles in the GUI are the simple reach limits: |M| ≤ l1+l2 and |M−B| ≤ l3+l4.
- `Robot.get_limits()` traces a second curve. For φ1 sampled in 0…6.27 rad, it intersects
  circle(A, l2+l4) with circle(B, l3), takes the upper point P, and stores the midpoint
  of A and P. That is the pen position when **l2 and l4 are collinear** (a singular pose),
  **but only when l2 == l4**. The midpoint is not the correct point for other lengths (see P-12).
- Not modelled: collisions between links, motor angle limits, and the solution branch
  flipping when the arms pass through a singular pose.

## Legacy `gui/` differences

`gui/mechanics/robot.py` uses the same IK formulas. It exposes the angles as `phi`
properties without the 0.05 snap and wraps with `% (2*math.pi)`. Its `set_phi_2` is a stub.
