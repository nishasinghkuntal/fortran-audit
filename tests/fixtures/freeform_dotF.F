#include "cppdefs.h"
      MODULE bc_module
!
!  Free-form Fortran that lives in a .F file, which is extremely common in
!  modern scientific codebases (ROMS, WPS, WRF). The extension historically
!  meant fixed form; here it only means "runs through the preprocessor".
!
      USE mod_kinds,   ONLY : r8
      USE mod_scalars, ONLY : Lm, Mm,                                   &
     &                        iwest, ieast
      implicit none

      PUBLIC :: apply_bc

      CONTAINS

      SUBROUTINE apply_bc (ng, tile, field)
      integer, intent(in) :: ng, tile
      real(r8), intent(inout) :: field(:,:)
      integer :: i, j

      DO j = 1, Mm
        DO i = 1, Lm
          field(i,j) = field(i,j) * 0.5_r8
        END DO
      END DO

      RETURN
      END SUBROUTINE apply_bc
      END MODULE bc_module
