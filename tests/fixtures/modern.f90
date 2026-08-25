module statistics
   use, intrinsic :: iso_fortran_env, only: real64
   implicit none
   private
   public :: mean

contains

   pure function mean(x) result(avg)
      real(real64), intent(in) :: x(:)
      real(real64) :: avg

      if (size(x) == 0) then
         avg = 0.0_real64
      else
         avg = sum(x) / real(size(x), real64)
      end if
   end function mean

end module statistics
