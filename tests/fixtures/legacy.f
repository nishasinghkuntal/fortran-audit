C     ------------------------------------------------------------------
C     SYNTHETIC TEST FIXTURE FOR fortran-audit.
C     Valid FORTRAN 77 that compiles cleanly under -std=legacy, written in
C     the worst house style of 1978. It computes a mean and nothing else.
C     ------------------------------------------------------------------
      PROGRAM DRIVER
      IMPLICIT DOUBLE PRECISION (A-H,O-Z)
      COMMON /STATE/ XBUF(100), NPTS
      REAL*8 TOTAL
      DIMENSION WORK(100,4)
      EQUIVALENCE (WORK(1,1), SCRATCH)
      DATA NPTS /10/
C
      CALL AVERAGE(XBUF, NPTS, TOTAL)
      IF (TOTAL .EQ. 0.0) GO TO 900
      IF (TOTAL) 10, 20, 30
   10 WRITE(6,*) 'NEGATIVE'
      GO TO 40
   20 WRITE(6,*) 'ZERO'
      GO TO 40
   30 WRITE(6,*) 'POSITIVE'
   40 CONTINUE
      DO 100 I = 1, 4
      DO 100 J = 1, NPTS
         WORK(J,I) = XBUF(J) - TOTAL
  100 CONTINUE
      TOTALSQUAREDACCUMULATOR = TOTAL * TOTAL + SCRATCH * SCRATCH + SCRATCH
      WRITE(6,*) TOTALSQUAREDACCUMULATOR
      GO TO 950
  900 PAUSE
  950 CONTINUE
      STOP
      END
C
      SUBROUTINE AVERAGE(X, N, AVG)
      REAL*8 X(*), AVG
      INTEGER N
      EXTERNAL HELPER
      AVG = 0.0D0
      IF (N .LE. 0) RETURN
      DO 200 I = 1, N
         AVG = AVG + X(I)
  200 CONTINUE
      AVG = AVG / DBLE(N)
      RETURN
      ENTRY AVERAGE2(X, N, AVG)
      AVG = 0.0D0
      RETURN
      END
C
      SUBROUTINE CHECKS(N, X, FLAG)
      IMPLICIT NONE
      INTEGER N
      REAL*8 X
      LOGICAL FLAG
C     Integer comparisons: must NOT be reported as float equality.
      IF (N .EQ. 0) FLAG = .TRUE.
      IF (N .NE. 10) FLAG = .FALSE.
C     Genuine float equality: MUST be reported.
      IF (X .EQ. 0.5D0) FLAG = .TRUE.
      RETURN
      END
