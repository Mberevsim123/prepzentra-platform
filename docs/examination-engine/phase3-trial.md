# Phase 3: real AI trial

Run on 2026-12-30 in a temporary database, since deleted. Subject: JAMB Mathematics. These are AI-written practice questions, not past questions.

## Result

| | |
| --- | --- |
| Topics found in JAMB's official syllabus | 21 kept, 2 refused |
| Questions written | 30 |
| Published | 28 |
| Refused by the checker | 2, both with a wrong answer |
| Recorded cost | US$1.42, including the syllabus and a small recheck |

Claude worked through all 30 by hand. The marked answer is right by the usual method in all 28 published questions. One of them is still faulty and should have been refused, one is loosely worded, and several early explanations gave false reasons for wrong options. The notes below mark the main ones.

The recorded cost is probably too high, because the models used have no price in the settings and are charged at a deliberately high default.

## What went wrong

- **Anthropic and OpenAI could not be used.** Both accounts have no credit. OpenAI has also retired `gpt-5`, the model named in the settings. `gpt-5.4` is listed for the key but could not be tried without credit.
- **Two smaller models did the work.** `gemini-3.5-flash-lite` wrote and `openai/gpt-oss-120b` on Groq checked. Groq's request limit also delayed one job, which finished on its retry.

## What changed

- Explanations show only the correct working. They no longer guess how a wrong option was reached. The last five questions use this rule.
- The writer and both checks are told to test every condition in the question. The faulty question still passed a recheck, so this needs a stronger checking model.
- Bullet marks are removed from explanations.

## Before switching any subject on

1. Add credit to Anthropic or OpenAI, so a stronger model can check.
2. If OpenAI is used, replace the retired model name in the settings.
3. Repeat a small trial and read the questions.

## The questions

### 1. Application of differentiation (refused)

A spherical balloon is inflated at the rate of 108 cubic centimetres per second. Find the rate of increase of its radius in centimetres per second when the radius is 3 centimetres.

- A. 1
- B. 9
- C. 3
- D. 27

**Marked answer: C.** The volume V of a sphere is given by V = (4/3)πr³. Differentiating both sides with respect to time t gives dV/dt = 4πr²(dr/dt). Substituting dV/dt = 108 and r = 3 into the equation yields 108 = 4π(3)²(dr/dt), which simplifies to 108 = 36π(dr/dt). However, taking π as approximately standard or checking the coefficient directly: 108 / 36 = 3. The likely mistake of 1 comes from forgetting to square the radius, 9 comes from missing the coefficient of 4, and 27 comes from cubing instead of differentiating properly.

Review note: Correctly refused: the answer should be 3/π.

### 2. Application of differentiation (published)

Find the maximum value of the function f(x) = 2x³ - 9x² + 12x + 1.

- A. 11
- B. 5
- C. 6
- D. 1

**Marked answer: C.** To find the turning points, differentiate f(x) to get f'(x) = 6x² - 18x + 12. Set f'(x) = 0, giving 6(x² - 3x + 2) = 0, which factorises to (x - 1)(x - 2) = 0. Thus, x = 1 and x = 2. Find the second derivative f''(x) = 12x - 18. Evaluating f''(1) = 12(1) - 18 = -6 (maximum at x = 1). Substituting x = 1 into the original function gives f(1) = 2(1)³ - 9(1)² + 12(1) + 1 = 2 - 9 + 12 + 1 = 6. The other options are values at x = 0, x = 2, or arithmetic errors.

Review note: Answer right, wording loose: 6 is a local maximum, since a cubic has no greatest value.

### 3. Application of differentiation (published)

The distance s metres travelled by a particle in t seconds is given by s = t³ - 6t² + 9t. Find the acceleration of the particle in metres per square second when t = 2 seconds.

- A. -3
- B. 0
- C. 12
- D. 3

**Marked answer: B.** Velocity v is the first derivative of displacement with respect to time: v = ds/dt = 3t² - 12t + 9. Acceleration a is the derivative of velocity with respect to time: a = dv/dt = 6t - 12. Substituting t = 2 into the acceleration formula gives a = 6(2) - 12 = 12 - 12 = 0. The mistake -3 comes from substituting into velocity instead of acceleration, 3 comes from wrong arithmetic, and 12 comes from omitting the subtraction part.

### 4. Application of differentiation (published)

What is the minimum value of y = x² - 4x + 7?

- A. 3
- B. 11
- C. 2
- D. 7

**Marked answer: A.** Find the derivative dy/dx = 2x - 4 and set it to zero to find the turning point: 2x - 4 = 0, so x = 2. Substituting x = 2 back into the equation gives y = (2)² - 4(2) + 7 = 4 - 8 + 7 = 3. Alternatively, complete the square: y = (x - 2)² + 3, where the minimum value is clearly 3. The value 7 is the y-intercept, 2 is the x-value where the minimum occurs, and 11 is a calculation mistake.

### 5. Application of differentiation (published)

The side of a square is increasing at the rate of 2 centimetres per second. At what rate in square centimetres per second is the area increasing when the side length is 5 centimetres?

- A. 4
- B. 25
- C. 10
- D. 20

**Marked answer: D.** Let the side of the square be x and the area be A. Then A = x². Differentiating with respect to time t gives dA/dt = 2x (dx/dt). Given that dx/dt = 2 and x = 5, we substitute these values in: dA/dt = 2(5)(2) = 20. The mistake 4 is just the square of the rate, 10 comes from forgetting to multiply by 2, and 25 is the area itself rather than the rate of change.

### 6. Binary Operations (published)

If the binary operation star is defined on the set of real numbers by x star y = x + y - 3xy, find the identity element.

- A. 3
- B. 0
- C. 1/3
- D. 1

**Marked answer: B.** To find the identity element e, we use the property that x star e = x for any real number x. Substituting the definition gives x + e - 3xe = x. Subtracting x from both sides yields e - 3xe = 0, which factors as e(1 - 3x) = 0. For this equation to hold for all x, e must be 0. The wrong option 1 comes from a sign error when solving the linear equation. The option 3 results from confusing the identity element with the value that makes the operation zero. The option 1/3 is a mix-up with the coefficient of the product term.

### 7. Binary Operations (published)

A binary operation delta is defined on the set of integers as a delta b = a + b + ab. Find the inverse of 2 under this operation, given that the identity element is 0.

- A. -2/3
- B. -3/2
- C. 2/3
- D. 0

**Marked answer: A.** Let the inverse of 2 be x. By definition, 2 delta x = e, where e is the identity element 0. Using the given rule, 2 + x + (2)(x) = 0. Simplifying gives 2 + 3x = 0. Solving for x yields x = -2/3. The wrong option 2/3 ignores the negative sign during transposition. The option -3/2 is the reciprocal of the correct answer, which is a common confusion with multiplicative inverses. The option 0 is the identity element itself, not an inverse.

Review note: **Should have been refused.** The question is about integers, but the answer is a fraction. The checker passed it twice.

### 8. Binary Operations (published)

The binary operation circle is defined on the set of real numbers by m circle n = m² + n². Determine whether the operation is commutative and associative.

- A. Commutative only
- B. Associative only
- C. Neither commutative nor associative
- D. Both commutative and associative

**Marked answer: A.** Commutativity requires m circle n = n circle m. Since m² + n² = n² + m² for all real numbers, the operation is commutative. Associativity requires (m circle n) circle p = m circle (n circle p). Testing with numbers, let m = 1, n = 2, p = 3. Then (1² + 2²) circle 3 = 5 circle 3 = 5² + 3² = 34. On the other hand, 1 circle (2² + 3²) = 1 circle 13 = 1² + 13² = 170. Since 34 does not equal 170, the operation is not associative. The option stating it is both is wrong because it fails the associativity test. The option stating associative only reverses the properties. The option stating neither fails because commutativity clearly holds.

### 9. Binary Operations (published)

A binary operation triangle is defined on the set of integers by x triangle y = x + 2y. Is the operation commutative?

- A. No, because subtraction is implied by the coefficients.
- B. Yes, because addition is commutative.
- C. No, because x + 2y is not equal to y + 2x in general.
- D. Yes, because the set of integers is closed.

**Marked answer: C.** An operation is commutative if changing the order of the operands does not change the result: x triangle y = y triangle x. Here, x triangle y = x + 2y, whereas y triangle x = y + 2x. Since x + 2y and y + 2x are generally different for distinct integers (for example, 1 triangle 3 = 1 + 6 = 7, but 3 triangle 1 = 3 + 2 = 5), the operation is not commutative. The wrong option claiming it is commutative because of addition confuses the commutativity of standard addition with the custom rule given. The option about closure is irrelevant to commutativity. The option mentioning subtraction is factually incorrect as the rule only uses addition.

### 10. Binary Operations (published)

If the binary operation hash is defined by a hash b = ab - a - b + 2 for all integers, find the value of 3 hash 4.

- A. 7
- B. 9
- C. 11
- D. 5

**Marked answer: A.** Substitute a = 3 and b = 4 into the given definition: 3 hash 4 = (3)(4) - 3 - 4 + 2. Calculate the product: 12 - 3 - 4 + 2. Perform the subtraction and addition from left to right: 9 - 4 + 2 = 5 + 2 = 7. The wrong option 5 arises from forgetting to add the final 2. The option 11 comes from adding all the terms instead of subtracting a and b. The option 9 results from an arithmetic error during the subtraction steps.

Review note: Answer right. The reason given for the wrong option 11 is false.

### 11. Coordinate Geometry (published)

Find the distance between the points P(1, -2) and Q(4, 2).

- A. 25
- B. 5
- C. √7
- D. 7

**Marked answer: B.** Recall the distance formula between two points (x₁, y₁) and (x₂, y₂) is given by d = √((x₂ - x₁)² + (y₂ - y₁)₂). Substituting the coordinates, d = √((4 - 1)² + (2 - (-2))²) = √(3² + 4²) = √(9 + 16) = √25 = 5. Choosing 7 comes from wrongly adding the differences instead of squaring them, √7 comes from adding the coordinates directly without squaring, and 25 is the squared distance before taking the square root.

### 12. Coordinate Geometry (published)

Determine the gradient of the straight line passing through the points (-2, 3) and (4, -5).

- A. -3/4
- B. 3/4
- C. 4/3
- D. -4/3

**Marked answer: D.** The gradient m of a line passing through (x₁, y₁) and (x₂, y₂) is calculated as m = (y₂ - y₁) / (x₂ - x₁). Substituting the values, m = (-5 - 3) / (4 - (-2)) = -8 / 6 = -4/3. The option 4/3 arises from a sign error in the numerator, -3/4 comes from inverting the change in y and change in x, and 3/4 is both inverted and has a sign error.

### 13. Coordinate Geometry (published)

Find the equation of the straight line that passes through the point (2, -3) and has a gradient of 1/2.

- A. 2x - y - 7 = 0
- B. x - 2y + 8 = 0
- C. x - 2y - 8 = 0
- D. x + 2y + 4 = 0

**Marked answer: C.** Use the point-slope form of a linear equation: y - y₁ = m(x - x₁). Substitute m = 1/2, x₁ = 2, and y₁ = -3 to get y - (-3) = (1/2)(x - 2). Multiply through by 2: 2(y + 3) = 1(x - 2), which expands to 2y + 6 = x - 2. Rearranging terms gives x - 2y - 8 = 0. The wrong options come from sign errors during expansion or transposition.

### 14. Coordinate Geometry (published)

Find the coordinates of the midpoint of the line segment joining the points A(-3, 5) and B(7, -1).

- A. (4, 4)
- B. (5, 3)
- C. (2, 3)
- D. (2, 2)

**Marked answer: D.** The midpoint formula for points (x₁, y₁) and (x₂, y₂) is ((x₁ + x₂) / 2, (y₁ + y₂) / 2). Substitute the values to get ((-3 + 7) / 2, (5 + (-1)) / 2) = (4 / 2, 4 / 2) = (2, 2). The option (5, 3) comes from subtracting coordinates instead of adding, (2, 3) has an arithmetic error in the y-coordinate, and (4, 4) comes from failing to divide the sum by 2.

### 15. Coordinate Geometry (published)

Find the equation of the line that passes through the point (-1, 4) and is perpendicular to the line 2x - 3y + 6 = 0.

- A. 2x - 3y + 14 = 0
- B. 3x + 2y - 5 = 0
- C. 2x + 3y - 10 = 0
- D. 3x - 2y + 11 = 0

**Marked answer: B.** First, find the gradient of the given line 2x - 3y + 6 = 0 by rewriting it in slope-intercept form: 3y = 2x + 6, so y = (2/3)x + 2, giving a gradient of 2/3. The gradient of a line perpendicular to this is the negative reciprocal, which is -3/2. Using the point-slope form with point (-1, 4) and gradient -3/2: y - 4 = (-3/2)(x - (-1)). Multiply by 2: 2y - 8 = -3(x + 1), which expands to 2y - 8 = -3x - 3, leading to 3x + 2y - 5 = 0. The options with 2x - 3y or 3x - 2y with different constants arise from failing to use the negative reciprocal or making transposition errors.

### 16. Differentiation (published)

Evaluate the limit as x approaches 2 of the function (x² - 4) / (x - 2).

- A. 2
- B. Does not exist
- C. 4
- D. 0

**Marked answer: C.** Substitute x = 2 directly into the expression to get 0 / 0, which is an indeterminate form. Factor the numerator as a difference of two squares: (x - 2)(x + 2). Cancel the common factor (x - 2) from the numerator and denominator to leave x + 2. Substitute x = 2 into x + 2 to get 2 + 2 = 4. Choosing 0 is a mistake from setting the numerator to zero without simplifying, while 2 comes from incorrect cancellation.

### 17. Differentiation (published)

Find the derivative of the function y = 4x³ - 5x² + 7 with respect to x.

- A. 4x² - 5x
- B. 12x³ - 10x²
- C. 12x² - 10x
- D. 12x² - 10x + 7

**Marked answer: C.** Use the power rule for differentiation, which states that the derivative of axⁿ is anxⁿ⁻¹. Differentiate the first term 4x³ to get 4 × 3x² = 12x². Differentiate the second term -5x² to get -5 × 2x = -10x. The derivative of the constant 7 is 0. Combining these gives 12x² - 10x. Including + 7 forgets that constants differentiate to zero, while the other distractors misapply the power rule.

### 18. Differentiation (published)

What is the differential coefficient of y = (3x - 1)⁵ with respect to x?

- A. 45(3x - 1)⁴
- B. 5(3x - 1)⁴
- C. 3(3x - 1)⁴
- D. 15(3x - 1)⁴

**Marked answer: D.** Apply the chain rule for composite functions. Let u = 3x - 1, so y = u⁵. Differentiate y with respect to u to get dy/du = 5u⁴ = 5(3x - 1)⁴. Differentiate u with respect to x to get du/dx = 3. Multiply dy/du by du/dx to get 5(3x - 1)⁴ × 3 = 15(3x - 1)⁴. Omitting the derivative of the inner function gives 5(3x - 1)⁴, and multiplying both coefficients incorrectly gives 45.

### 19. Differentiation (published)

Find the derivative of the function f(x) = 3sin(x) + 2cos(x) with respect to x.

- A. 3cos(x) + 2sin(x)
- B. 3cos(x) - 2sin(x)
- C. -3cos(x) + 2sin(x)
- D. -3sin(x) - 2cos(x)

**Marked answer: B.** Recall the standard trigonometric derivatives: the derivative of sin(x) is cos(x), and the derivative of cos(x) is -sin(x). Differentiate 3sin(x) to obtain 3cos(x). Differentiate 2cos(x) to obtain 2(-sin(x)) = -2sin(x). Combine the terms to get 3cos(x) - 2sin(x). Reversing the signs of the derivatives is a common mistake when dealing with the negative sign in the derivative of cosine.

### 20. Differentiation (published)

Determine the limit of (x² - x - 6) / (x - 3) as x tends to 3.

- A. 1
- B. 5
- C. 0
- D. 3

**Marked answer: B.** Direct substitution of x = 3 gives the indeterminate form 0 / 0. Factorise the quadratic numerator x² - x - 6 into (x - 3)(x + 2). Rewrite the expression as the limit as x tends to 3 of [(x - 3)(x + 2)] / (x - 3). Cancel the common term (x - 3) to leave the limit of x + 2 as x tends to 3. Substitute x = 3 to obtain 3 + 2 = 5. Other options arise from incorrect factorisation or improper cancellation.

### 21. Euclidean Geometry (published)

In a regular polygon, each interior angle is five times the size of each exterior angle. Find the number of sides of the polygon.

- A. 10
- B. 12
- C. 5
- D. 6

**Marked answer: B.** For any regular polygon, the sum of an interior angle and its corresponding exterior angle is always 180 degrees. Let the exterior angle be x degrees, so the interior angle is 5x degrees. Therefore, x + 5x = 180, which means 6x = 180, giving x = 30 degrees. The number of sides of a regular polygon is given by 360 divided by the size of the exterior angle, which is 360 / 30 = 12 sides. The incorrect options arise from miscalculating the interior and exterior angle relationship or dividing the total angle sum incorrectly.

### 22. Euclidean Geometry (published)

Two parallel lines AB and CD are cut by a transversal line. If one of the interior alternate angles is given as (3x - 15) degrees and the other as (2x + 10) degrees, find the value of x.

- A. 10
- B. 25
- C. 5
- D. 50

**Marked answer: B.** When two parallel lines are cut by a transversal, alternate interior angles are equal to each other. We can set up the equation 3x - 15 = 2x + 10. Subtracting 2x from both sides gives x - 15 = 10, and adding 15 to both sides yields x = 25. Choosing 5 results from subtracting instead of adding, and other wrong options come from algebraic errors in transposing terms.

### 23. Euclidean Geometry (published)

A chord of length 24 cm is at a distance of 5 cm from the centre of a circle. Find the radius of the circle.

- A. 19 cm
- B. 13 cm
- C. 10 cm
- D. 17 cm

**Marked answer: B.** Perpendicular from the centre of a circle to a chord bisects the chord. Therefore, half of the chord length is 24 / 2 = 12 cm. The radius, the half-chord, and the perpendicular distance from the centre form a right-angled triangle where the radius is the hypotenuse. Using Pythagoras theorem, radius squared = 12² + 5² = 144 + 25 = 169. Taking the square root gives a radius of 13 cm. The distractor 17 cm comes from adding 12 and 5 instead of squaring them, and 19 cm comes from adding the full chord and distance incorrectly.

Review note: Answer right. The reason given for the wrong option 19 cm is false.

### 24. Euclidean Geometry (published)

In a cyclic quadrilateral PQRS, angle PQR = 85 degrees and angle QRS = 100 degrees. Find the size of angle SPQ.

- A. 85 degrees
- B. 80 degrees
- C. 100 degrees
- D. 95 degrees

**Marked answer: B.** Opposite angles of a cyclic quadrilateral sum up to 180 degrees. Angle SPQ is opposite to angle QRS in the cyclic quadrilateral PQRS. Therefore, angle SPQ + angle QRS = 180 degrees. Substituting the given value, angle SPQ + 100 = 180, which gives angle SPQ = 180 - 100 = 80 degrees. The other angles are given in the question as distractors to mislead candidates who confuse opposite angles with adjacent angles.

### 25. Euclidean Geometry (published)

From a point P, a geometric construction is made to bisect a given angle XYZ. Which of the following describes the correct initial step involving a pair of compasses?

- A. With centre Z, draw a line segment connecting to point P.
- B. With centre Y, draw an arc to cut the arms YX and YZ at two points.
- C. With centre P, draw two parallel lines intersecting the arms of the angle.
- D. With centre X, draw an arc of any radius across the interior of the angle.

**Marked answer: B.** To construct an angle bisector of angle XYZ, the standard geometric procedure begins by placing the compass needle at the vertex Y and drawing an arc that intersects both arms YX and YZ. From those intersection points, subsequent arcs are drawn to find the equidistant point. Starting at X or Z fails to centre the arc at the vertex, and using point P prematurely ignores standard construction protocols.

### 26. Permutation and Combination (refused)

Find the number of different ways in which the letters of the word COMMITTEE can be arranged.

- A. 453,600
- B. 226,800
- C. 907,200
- D. 3,628,800

**Marked answer: A.** The word COMMITTEE contains 9 letters in total, with the letter M appearing 2 times, the letter T appearing 2 times, and the letter E appearing 2 times. The number of distinguishable arrangements is found by dividing the factorial of the total number of letters by the product of the factorials of the frequencies of each repeated letter. This gives 9 factorial divided by the product of 2 factorial, 2 factorial, and 2 factorial. Evaluating this yields 362,880 divided by 8, which results in 453,600.

Review note: Correctly refused: the answer should be 45,360.

### 27. Permutation and Combination (published)

In how many ways can 5 people be seated around a circular table?

- A. 120
- B. 12
- C. 24
- D. 60

**Marked answer: C.** The number of ways to arrange n distinct objects in a circular order is given by the formula (n - 1) factorial. For 5 people, this is 5 minus 1 all in factorial, which equals 4 factorial. Calculating 4 factorial gives 4 times 3 times 2 times 1, which equals 24.

### 28. Permutation and Combination (published)

Find the number of ways a committee of 4 can be chosen from 7 men and 5 women if the committee must contain exactly 2 men and 2 women.

- A. 210
- B. 140
- C. 495
- D. 420

**Marked answer: A.** The number of ways to choose 2 men from 7 is given by 7 combination 2, which equals 21. The number of ways to choose 2 women from 5 is given by 5 combination 2, which equals 10. By the fundamental counting principle, the total number of ways to form the committee is the product of these two combinations, which is 21 multiplied by 10, giving 210.

### 29. Permutation and Combination (published)

Find the number of different linear arrangements of all the letters in the word MISSISSIPPI.

- A. 3,991,680
- B. 11,550
- C. 34,650
- D. 69,300

**Marked answer: C.** The word MISSISSIPPI has 11 letters in total, where the letter I appears 4 times, the letter S appears 4 times, and the letter P appears 2 times. The number of distinct linear arrangements is 11 factorial divided by the product of 4 factorial, 4 factorial, and 2 factorial. This evaluates to 39,916,800 divided by the product of 24, 24, and 2, which simplifies to 39,916,800 divided by 1,152, resulting in 34,650.

### 30. Permutation and Combination (published)

How many 3-digit numbers can be formed from the digits 1, 2, 3, 4, 5, and 6 if no digit is repeated in any number?

- A. 120
- B. 216
- C. 720
- D. 60

**Marked answer: A.** To form a 3-digit number from 6 distinct digits without repetition, we use the permutation formula for selecting 3 items out of 6. This is calculated as 6 permutation 3, which is 6 factorial divided by the difference of 6 and 3 all in factorial. This gives 6 times 5 times 4, which equals 120.
