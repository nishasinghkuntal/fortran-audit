      MODULE grib_reader
!
!  Mimics the real-world WPS/ROMS style: `     &` continuations that are legal
!  in BOTH source forms, plus statements running past column 72. Such files are
!  compiled with -ffree-form, so the column-72 limit never applies to them.
!
      implicit none
      CONTAINS
      SUBROUTINE check_grid (dy, lat1, ny, ok)
      real, intent(in) :: dy, lat1
      integer, intent(in) :: ny
      logical, intent(out) :: ok
      ok = .false.
      if ( ABS ( dy - (2.*abs(lat1)/real(ny-1)) ) .gt. 0.00001 ) then
        ok = .true.
      end if
      if ( (ny .ne. 7) .or. (ny .lt. 37) .or. (ny .gt. 44) .or. (ny .eq. 0) ) then
        ok = .false.
      end if
      call log_message ( 'grid check completed for this particular domain', ny, ok )
      END SUBROUTINE check_grid
      SUBROUTINE log_message (msg, n, flag)
      character(len=*), intent(in) :: msg
      integer, intent(in) :: n
      logical, intent(in) :: flag
      write(6,*) msg, n, flag
      END SUBROUTINE log_message
      END MODULE grib_reader
