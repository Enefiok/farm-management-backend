import logging

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from rest_framework import status, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.farms.models import Farm, FarmMembership
from core.models import AuditEvent
from core.permissions import IsFarmMember
from .models import Account, Membership, Invitation
from .serializers import (
    RegisterSerializer, InviteUserSerializer, AcceptInvitationSerializer,
    PasswordResetRequestSerializer, PasswordResetConfirmSerializer
)

User = get_user_model()
logger = logging.getLogger(__name__)

# Roles that may send invitations for a farm.
INVITE_ROLES_ALLOWED = ('OWNER', 'ADMINISTRATOR')
# Roles that only an Owner may hand out.
OWNER_ONLY_ROLES = ('OWNER', 'ADMINISTRATOR')


# --- AUTH VIEWS ---

class RegisterView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            with transaction.atomic():
                user = serializer.save()
                account = Account.objects.create(name=f"{user.full_name}'s Account")
                Membership.objects.create(
                    user=user,
                    account=account,
                    role=Membership.RoleChoices.OWNER
                )
        except Exception:
            logger.exception("Registration failed")
            return Response(
                {"error": "Registration could not be completed. Please try again."},
                status=status.HTTP_400_BAD_REQUEST
            )

        login(request, user)
        return Response({
            "user": {"email": user.email, "full_name": user.full_name},
            "message": "Registration successful."
        }, status=status.HTTP_201_CREATED)


class LoginView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        email = request.data.get('email')
        password = request.data.get('password')

        if not isinstance(email, str) or not isinstance(password, str) or not email.strip() or not password:
            return Response(
                {"error": "Please provide both email and password."},
                status=status.HTTP_400_BAD_REQUEST
            )

        user = authenticate(request, username=email.lower().strip(), password=password)

        if user is not None:
            login(request, user)
            return Response({
                "user": {"email": user.email, "full_name": user.full_name},
                "message": "Login successful."
            })
        return Response({"error": "Invalid email or password."}, status=status.HTTP_401_UNAUTHORIZED)


class LogoutView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        logout(request)
        return Response({"message": "Logged out successfully."}, status=status.HTTP_200_OK)


class MeView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        user = request.user
        membership = Membership.objects.filter(user=user).select_related('account').first()

        return Response({
            "email": user.email,
            "full_name": user.full_name,
            "account_id": membership.account.id if membership else None,
            "role": membership.role if membership else None
        })


# --- PASSWORD RESET VIEWS ---

class PasswordResetRequestView(APIView):
    permission_classes = [permissions.AllowAny]

    GENERIC_MESSAGE = "If an account exists with this email, a reset link has been sent."

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email'].lower().strip()

        user = User.objects.filter(email__iexact=email).first()
        payload = {"message": self.GENERIC_MESSAGE}

        if user is not None:
            token = default_token_generator.make_token(user)
            uid = urlsafe_base64_encode(force_bytes(user.pk))

            # TODO (Phase 5): send the reset link by email here.
            # The uid and token must NEVER be returned in production, because
            # anyone could then reset any account's password using only its email.
            if settings.DEBUG:
                payload["uid"] = uid
                payload["token"] = token

        return Response(payload, status=status.HTTP_200_OK)


class PasswordResetConfirmView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            uid = force_str(urlsafe_base64_decode(serializer.validated_data['uid']))
            user = User.objects.get(pk=uid)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            user = None

        if user is not None and default_token_generator.check_token(user, serializer.validated_data['token']):
            user.set_password(serializer.validated_data['new_password'])
            user.save()
            return Response({"message": "Password has been reset successfully."})
        return Response({"error": "Invalid token or user ID."}, status=status.HTTP_400_BAD_REQUEST)


# --- INVITATION & USER MANAGEMENT VIEWS ---

class InviteUserView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        # The serializer validates shape only (email, farm_id, role choice).
        serializer = InviteUserSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data['email'].lower().strip()
        farm_id = serializer.validated_data['farm_id']
        role = serializer.validated_data['role']

        # The requester must be an Owner or Administrator of THIS farm.
        requester_membership = FarmMembership.objects.filter(
            farm_id=farm_id,
            user=request.user,
            role__in=INVITE_ROLES_ALLOWED
        ).select_related('farm').first()
        if requester_membership is None:
            return Response(
                {"error": "You do not have permission to invite users to this farm."},
                status=status.HTTP_403_FORBIDDEN
            )

        # Only an Owner may hand out the Owner or Administrator role.
        if role in OWNER_ONLY_ROLES and requester_membership.role != 'OWNER':
            return Response(
                {"error": "Only an Owner can assign the Owner or Administrator role."},
                status=status.HTTP_403_FORBIDDEN
            )

        farm = requester_membership.farm

        if FarmMembership.objects.filter(farm=farm, user__email__iexact=email).exists():
            return Response({"error": "User is already a member of this farm."}, status=status.HTTP_400_BAD_REQUEST)

        # Item 28: expire stale pending invitations first so the email can be re-invited.
        Invitation.objects.filter(
            farm=farm,
            email__iexact=email,
            status=Invitation.StatusChoices.PENDING,
            expires_at__lt=timezone.now()
        ).update(status=Invitation.StatusChoices.EXPIRED)

        if Invitation.objects.filter(
            farm=farm, email__iexact=email, status=Invitation.StatusChoices.PENDING
        ).exists():
            return Response({"error": "An active invitation already exists for this email."}, status=status.HTTP_400_BAD_REQUEST)

        invitation = Invitation.objects.create(
            email=email,
            farm=farm,
            role=role,
            created_by=request.user
        )

        # --- SEND THE EMAIL ---
        try:
            base_url = getattr(settings, 'FRONTEND_BASE_URL', 'http://127.0.0.1:5500')
            invite_link = f"{base_url}/pages/app.html#/accept-invite?token={invitation.token}"
            
            subject = f"You've been invited to join {farm.name} on AgroFlow"
            message = (
                f"Hello,\n\n"
                f"You have been invited to join the farm '{farm.name}' on AgroFlow as a {role}.\n\n"
                f"Please click the link below to accept your invitation:\n"
                f"{invite_link}\n\n"
                f"If you did not expect this email, please ignore it.\n\n"
                f"Best regards,\n"
                f"The AgroFlow Team"
            )
            
            send_mail(
                subject=subject,
                message=message,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[email],
                fail_silently=False,
            )
            print(f"✅ EMAIL SENT OK to {email}")
            
        except Exception as e:
            print(f"❌ EMAIL FAILED for {email}: {e}")
        # --- END SEND EMAIL ---

        AuditEvent.objects.create(
            actor=request.user,
            farm=farm,
            action="user_invited",
            details={"email": email, "role": role, "invitation_id": invitation.id}
        )

        return Response({
            "message": "Invitation sent successfully.",
            "token": invitation.token
        }, status=status.HTTP_201_CREATED)


class AcceptInvitationView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = AcceptInvitationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        token = serializer.validated_data['token']

        # Lock the row so two simultaneous requests cannot both accept the same invitation.
        with transaction.atomic():
            try:
                invitation = (
                    Invitation.objects.select_for_update()
                    .select_related('farm')
                    .get(token=token, status=Invitation.StatusChoices.PENDING)
                )
            except Invitation.DoesNotExist:
                return Response({"error": "Invalid or expired invitation."}, status=status.HTTP_400_BAD_REQUEST)

            if invitation.expires_at < timezone.now():
                invitation.status = Invitation.StatusChoices.EXPIRED
                invitation.save(update_fields=['status'])
                return Response({"error": "This invitation has expired."}, status=status.HTTP_400_BAD_REQUEST)

            if invitation.email.lower() != request.user.email.lower():
                return Response(
                    {"error": "This invitation is for a different email address."},
                    status=status.HTTP_403_FORBIDDEN
                )

            # Item 6 (decision: refuse). An invitation must never silently change
            # or fail to change an existing member's role.
            if FarmMembership.objects.filter(user=request.user, farm=invitation.farm).exists():
                return Response(
                    {"error": "You are already a member of this farm. Ask an owner to change your role if needed."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            FarmMembership.objects.create(
                user=request.user,
                farm=invitation.farm,
                role=invitation.role
            )

            invitation.status = Invitation.StatusChoices.ACCEPTED
            invitation.save(update_fields=['status'])

            AuditEvent.objects.create(
                actor=request.user,
                farm=invitation.farm,
                action="invitation_accepted",
                details={"role": invitation.role, "invitation_id": invitation.id}
            )

        return Response({"message": "Successfully joined the farm!"})


class FarmMembersView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        memberships = FarmMembership.objects.filter(farm_id=farm_pk).select_related('user')
        data = [
            {
                "id": m.id,
                "user_email": m.user.email,
                "full_name": m.user.full_name,
                "role": m.role,
                "joined_at": m.joined_at
            }
            for m in memberships
        ]
        return Response(data)


# =========================================================================
# INVITATION MANAGEMENT
# =========================================================================

class InvitationManagementView(APIView):
    """List pending invitations for a farm, or revoke a specific invitation."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request):
        farm_id = request.query_params.get('farm_id')
        if not farm_id:
            return Response({"error": "farm_id query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)

        # Check permission to view
        if not FarmMembership.objects.filter(user=request.user, farm_id=farm_id).exists():
            return Response({"error": "Access denied."}, status=status.HTTP_403_FORBIDDEN)

        invites = Invitation.objects.filter(farm_id=farm_id, status=Invitation.StatusChoices.PENDING)
        data = [
            {
                "id": inv.id,
                "email": inv.email,
                "role": inv.role,
                "created_at": inv.created_at.isoformat() if inv.created_at else None,
                "expires_at": inv.expires_at.isoformat() if inv.expires_at else None,
            }
            for inv in invites
        ]
        return Response(data)

    def delete(self, request):
        invite_id = request.data.get('invitation_id')
        farm_id = request.data.get('farm_id')
        
        if not invite_id or not farm_id:
            return Response({"error": "invitation_id and farm_id are required."}, status=status.HTTP_400_BAD_REQUEST)

        # Only Owner/Admin can revoke
        membership = FarmMembership.objects.filter(
            user=request.user, farm_id=farm_id, role__in=INVITE_ROLES_ALLOWED
        ).first()
        if not membership:
            return Response({"error": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        try:
            invite = Invitation.objects.get(id=invite_id, farm_id=farm_id, status=Invitation.StatusChoices.PENDING)
            # Mark as expired or simply delete it
            invite.delete()
            return Response({"message": "Invitation revoked."})
        except Invitation.DoesNotExist:
            return Response({"error": "Invitation not found."}, status=status.HTTP_404_NOT_FOUND)