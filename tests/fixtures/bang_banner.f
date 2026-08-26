!
!-------SUBROUTINE DEMO_SOLVER
!       Banner comments written with ! are legal in fixed form too, so they
!       are no evidence of free form. This file is fixed: it has c comments
!       in column 1, which free form would reject outright.
!
      SUBROUTINE DEMO_SOLVER(N, X)
      IMPLICIT NONE
      INTEGER N
      REAL*8 X
      X = 0.0D0
c     if (n.eq.1) x = 1.0 * 0.5 + 1
c     this commented-out line must not be analysed as code
      IF (N .GT. 0) X = 1.0D0
      RETURN
      END
