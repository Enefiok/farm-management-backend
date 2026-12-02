from rest_framework import serializers
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from .models import Membership

User = get_user_model()


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=True, validators=[validate_password])
    password2 = serializers.CharField(write_only=True, required=True)

    class Meta:
        model = User
        fields = ('email', 'full_name', 'password', 'password2')

    def validate(self, attrs):
        if attrs['password'] != attrs.pop('password2'):
            raise serializers.ValidationError({"password": "Password fields didn't match."})

        attrs['email'] = attrs['email'].lower().strip()
        attrs['full_name'] = attrs['full_name'].strip()

        if not attrs['full_name']:
            raise serializers.ValidationError({"full_name": "Full name is required."})

        if User.objects.filter(email__iexact=attrs['email']).exists():
            raise serializers.ValidationError({"email": "A user with this email already exists."})

        return attrs

    def create(self, validated_data):
        return User.objects.create_user(
            email=validated_data['email'],
            full_name=validated_data['full_name'],
            password=validated_data['password']
        )


class InviteUserSerializer(serializers.Serializer):
    """
    Shape validation only. Who is allowed to invite whom is decided in
    InviteUserView, against the requester's FarmMembership for that farm.
    """
    email = serializers.EmailField()
    farm_id = serializers.IntegerField(min_value=1)
    role = serializers.ChoiceField(choices=Membership.RoleChoices.choices)


class AcceptInvitationSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=255)


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField(write_only=True, required=True, validators=[validate_password])