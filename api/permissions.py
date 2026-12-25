from rest_framework.permissions import BasePermission
class RolePermission(BasePermission):
    allowed_roles = ()
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and
                    (request.user.is_staff or request.user.role in self.allowed_roles))
class IsCustomer(RolePermission): allowed_roles=("customer",)
class IsRestaurant(RolePermission): allowed_roles=("restaurant",)
class IsRider(RolePermission): allowed_roles=("rider",)
