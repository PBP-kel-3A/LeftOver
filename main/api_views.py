
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from rest_framework import status
from rest_framework.authentication import TokenAuthentication
from rest_framework.authtoken.models import Token
from rest_framework.decorators import (
    api_view,
    permission_classes,
    authentication_classes,
)
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response


def account_data(user):
    return {
        "user_id": user.pk,
        "username": user.username,
        "is_staff": user.is_staff,
        "is_superuser": user.is_superuser,
    }


def error(message, code=400):
    return Response(
        {
            "status": False,
            "message": message,
        },
        status=code,
    )


@api_view(["POST"])
@permission_classes([AllowAny])
@authentication_classes([])
def login_api(request):
    username = request.data.get("username")
    password = request.data.get("password")

    if (
        not isinstance(username, str)
        or not isinstance(password, str)
        or not username.strip()
        or not password
    ):
        return error("Username dan password wajib diisi.")

    user = authenticate(
        request,
        username=username.strip(),
        password=password,
    )

    if user is None or not user.is_active:
        return error(
            "Username atau password salah, atau akun tidak aktif.",
            status.HTTP_401_UNAUTHORIZED,
        )

    token, _ = Token.objects.get_or_create(user=user)

    return Response(
        {
            "status": True,
            "message": "Login berhasil!",
            "token": token.key,
            **account_data(user),
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([AllowAny])
@authentication_classes([])
def register_api(request):
    username = request.data.get("username")
    password = request.data.get(
        "password1",
        request.data.get("password"),
    )
    password2 = request.data.get("password2")

    if (
        not isinstance(username, str)
        or not username.strip()
        or not isinstance(password, str)
        or not password
    ):
        return error("Username dan password wajib diisi.")

    if not isinstance(password2, str) or password != password2:
        return error(
            "Konfirmasi password wajib diisi dan harus cocok."
        )

    username = User.normalize_username(username.strip())
    user = User(username=username)

    try:
        User._meta.get_field("username").clean(username, user)
        validate_password(password, user=user)

    except ValidationError as exc:
        return error(" ".join(exc.messages))

    if User.objects.filter(username=username).exists():
        return error("Username sudah digunakan.")

    try:
        with transaction.atomic():
            user = User.objects.create_user(
                username=username,
                password=password,
            )

    except IntegrityError:
        if User.objects.filter(username=username).exists():
            return error("Username sudah digunakan.")
        raise

    return Response(
        {
            "status": True,
            "message": "Akun berhasil dibuat!",
            "username": user.username,
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
@authentication_classes([TokenAuthentication])
def me_api(request):
    return Response(
        {
            "status": True,
            **account_data(request.user),
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@authentication_classes([TokenAuthentication])
def logout_api(request):
    username = request.user.username

    request.auth.delete()

    return Response(
        {
            "status": True,
            "message": "Logout berhasil!",
            "username": username,
        },
        status=status.HTTP_200_OK,
    )
