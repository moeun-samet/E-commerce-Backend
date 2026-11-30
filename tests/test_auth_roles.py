import unittest

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.models.user import User, UserRole
from app.routers.auth import update_user
from app.schemas.auth import CreateUserRequest, UpdateUserRequest


class StaffRoleSchemaTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(bind=self.engine)
        self.session = sessionmaker(bind=self.engine)()
        self.admin = User(
            email="admin@example.test",
            role=UserRole.ADMIN.value,
            is_active=True,
        )
        self.session.add(self.admin)
        self.session.commit()
        self.session.refresh(self.admin)

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_create_user_accepts_supported_role_presets(self):
        for role in ("admin", "cashier", "driver", "customer"):
            with self.subTest(role=role):
                request = CreateUserRequest(
                    email="staff@example.test",
                    password="test-password",
                    role=role,
                )
                self.assertEqual(request.role, role)

    def test_create_user_rejects_unknown_role(self):
        with self.assertRaises(ValidationError):
            CreateUserRequest(
                email="staff@example.test",
                password="test-password",
                role="superuser",
            )

    def test_update_user_rejects_unknown_role(self):
        with self.assertRaises(ValidationError):
            UpdateUserRequest(role="superuser")

    def test_update_user_can_leave_role_unchanged(self):
        self.assertIsNone(UpdateUserRequest().role)

    def test_last_active_admin_cannot_be_demoted_or_deactivated(self):
        for update in (
            UpdateUserRequest(role=UserRole.CASHIER.value),
            UpdateUserRequest(is_active=False),
        ):
            with self.subTest(update=update.model_dump(exclude_unset=True)):
                with self.assertRaises(HTTPException) as error:
                    update_user(
                        self.admin.id,
                        update,
                        current_user=self.admin,
                        db=self.session,
                    )
                self.assertEqual(error.exception.status_code, 400)
                self.session.refresh(self.admin)
                self.assertEqual(self.admin.role, UserRole.ADMIN.value)
                self.assertTrue(self.admin.is_active)

    def test_admin_can_be_demoted_when_another_active_admin_exists(self):
        another_admin = User(
            email="another-admin@example.test",
            role=UserRole.ADMIN.value,
            is_active=True,
        )
        self.session.add(another_admin)
        self.session.commit()

        updated = update_user(
            self.admin.id,
            UpdateUserRequest(role=UserRole.CASHIER.value),
            current_user=another_admin,
            db=self.session,
        )

        self.assertEqual(updated.role, UserRole.CASHIER.value)


if __name__ == "__main__":
    unittest.main()
