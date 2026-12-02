import unittest

from fastapi import HTTPException
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.models.order import OrderStatus
from app.models.product import Product
from app.models.user import User, UserRole
from app.services.seed_data import migrate_and_seed
from app.routers.orders import (
    create_order,
    get_delivery_tracking,
    get_active_drivers,
    get_driver_assigned_orders,
    update_driver_location,
    update_order_status,
)
from app.schemas.order import (
    DriverLocationUpdate,
    OrderCreate,
    OrderItemCreate,
    OrderStatusUpdate,
)


class OrderWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(bind=self.engine)
        self.session = sessionmaker(bind=self.engine)()
        self.customer = User(email="customer@example.test", role=UserRole.CUSTOMER.value)
        self.admin = User(email="admin@example.test", role=UserRole.ADMIN.value)
        self.driver = User(
            email="driver@example.test",
            full_name="Test Driver",
            phone="+85510000000",
            role=UserRole.DRIVER.value,
        )
        self.other_driver = User(email="other-driver@example.test", role=UserRole.DRIVER.value)
        self.other_customer = User(email="other@example.test", role=UserRole.CUSTOMER.value)
        self.product = Product(name="Test product", price=3.5, category="Test", stock=2)
        self.session.add_all(
            [
                self.customer,
                self.admin,
                self.driver,
                self.other_driver,
                self.other_customer,
                self.product,
            ]
        )
        self.session.commit()
        self.session.refresh(self.customer)
        self.session.refresh(self.admin)
        self.session.refresh(self.driver)
        self.session.refresh(self.other_driver)
        self.session.refresh(self.other_customer)
        self.session.refresh(self.product)

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def _create_order(self, quantity):
        return create_order(
            OrderCreate(
                order_type="TAKEAWAY",
                delivery_address="Test pickup",
                contact_phone="00000000",
                items=[
                    OrderItemCreate(product_id=self.product.id, quantity=quantity)
                ],
            ),
            self.customer,
            self.session,
        )

    def test_order_rejects_quantity_above_stock(self):
        with self.assertRaises(HTTPException) as raised:
            self._create_order(3)

        self.assertEqual(raised.exception.status_code, 409)
        self.session.refresh(self.product)
        self.assertEqual(self.product.stock, 2)

    def test_cancellation_restores_stock_only_once(self):
        order = self._create_order(1)
        self.session.refresh(self.product)
        self.assertEqual(self.product.stock, 1)

        update = OrderStatusUpdate(status=OrderStatus.CANCELLED.value)
        update_order_status(order.id, update, self.admin, self.session)
        update_order_status(order.id, update, self.admin, self.session)

        self.session.refresh(self.product)
        self.assertEqual(self.product.stock, 2)

    def test_customer_cannot_track_another_customers_order(self):
        order = self._create_order(1)

        with self.assertRaises(HTTPException) as raised:
            get_delivery_tracking(order.id, self.other_customer, self.session)

        self.assertEqual(raised.exception.status_code, 403)

    def test_delivery_coordinates_are_saved_and_returned_for_tracking(self):
        order = create_order(
            OrderCreate(
                order_type="DELIVERY",
                delivery_address="Test destination",
                contact_phone="+85512345678",
                delivery_latitude=11.5621,
                delivery_longitude=104.916,
                items=[OrderItemCreate(product_id=self.product.id, quantity=1)],
            ),
            self.customer,
            self.session,
        )

        self.assertEqual(order.delivery_latitude, 11.5621)
        self.assertEqual(order.delivery_longitude, 104.916)

        tracking = get_delivery_tracking(order.id, self.customer, self.session)
        self.assertEqual(tracking.delivery_latitude, 11.5621)
        self.assertEqual(tracking.delivery_longitude, 104.916)

    def test_delivery_coordinates_must_be_provided_as_a_pair(self):
        order = OrderCreate(
            order_type="DELIVERY",
            delivery_address="Test destination",
            contact_phone="+85512345678",
            delivery_latitude=11.5621,
            items=[OrderItemCreate(product_id=self.product.id, quantity=1)],
        )

        with self.assertRaises(HTTPException) as raised:
            create_order(order, self.customer, self.session)

        self.assertEqual(raised.exception.status_code, 422)

    def test_existing_database_migration_adds_destination_coordinates(self):
        self.session.execute(text("ALTER TABLE orders DROP COLUMN delivery_latitude"))
        self.session.execute(text("ALTER TABLE orders DROP COLUMN delivery_longitude"))
        self.session.commit()

        migrate_and_seed(self.session)

        columns = {
            column["name"]
            for column in inspect(self.engine).get_columns("orders")
        }
        self.assertIn("delivery_latitude", columns)
        self.assertIn("delivery_longitude", columns)

    def test_invalid_order_status_transition_is_rejected(self):
        order = self._create_order(1)

        with self.assertRaises(HTTPException) as raised:
            update_order_status(
                order.id,
                OrderStatusUpdate(status=OrderStatus.DELIVERED.value),
                self.admin,
                self.session,
            )

        self.assertEqual(raised.exception.status_code, 409)

    def test_driver_assignment_and_location_updates_are_private(self):
        order = self._create_order(1)
        update_order_status(
            order.id,
            OrderStatusUpdate(status=OrderStatus.PREPARING.value),
            self.admin,
            self.session,
        )
        dispatched = update_order_status(
            order.id,
            OrderStatusUpdate(
                status=OrderStatus.OUT_FOR_DELIVERY.value,
                driver_user_id=self.driver.id,
                estimated_delivery_minutes=18,
            ),
            self.admin,
            self.session,
        )

        self.assertEqual(dispatched.driver_name, "Test Driver")
        self.assertEqual(dispatched.driver_phone, "+85510000000")
        self.assertEqual(dispatched.estimated_delivery_minutes, 18)
        self.assertEqual(
            [assigned.id for assigned in get_driver_assigned_orders(self.driver, self.session)],
            [order.id],
        )

        update_driver_location(
            order.id,
            DriverLocationUpdate(latitude=11.5621, longitude=104.916),
            self.driver,
            self.session,
        )
        tracking = get_delivery_tracking(order.id, self.customer, self.session)
        self.assertEqual(tracking.driver_latitude, 11.5621)
        self.assertEqual(tracking.driver_longitude, 104.916)
        self.assertIsNotNone(tracking.driver_location_updated_at)

    def test_driver_cannot_update_an_unassigned_order_location(self):
        order = self._create_order(1)

        with self.assertRaises(HTTPException) as raised:
            update_driver_location(
                order.id,
                DriverLocationUpdate(latitude=11.5621, longitude=104.916),
                self.driver,
                self.session,
            )

        self.assertEqual(raised.exception.status_code, 403)

    def test_dispatch_requires_an_active_driver_assignment(self):
        order = self._create_order(1)
        update_order_status(
            order.id,
            OrderStatusUpdate(status=OrderStatus.PREPARING.value),
            self.admin,
            self.session,
        )

        with self.assertRaises(HTTPException) as raised:
            update_order_status(
                order.id,
                OrderStatusUpdate(status=OrderStatus.OUT_FOR_DELIVERY.value),
                self.admin,
                self.session,
            )

        self.assertEqual(raised.exception.status_code, 409)

    def test_staff_cannot_assign_a_non_driver_account(self):
        order = self._create_order(1)
        update_order_status(
            order.id,
            OrderStatusUpdate(status=OrderStatus.PREPARING.value),
            self.admin,
            self.session,
        )

        with self.assertRaises(HTTPException) as raised:
            update_order_status(
                order.id,
                OrderStatusUpdate(
                    status=OrderStatus.OUT_FOR_DELIVERY.value,
                    driver_user_id=self.customer.id,
                ),
                self.admin,
                self.session,
            )

        self.assertEqual(raised.exception.status_code, 404)

    def test_staff_driver_list_contains_only_active_driver_accounts(self):
        self.other_driver.is_active = False
        self.session.commit()

        drivers = get_active_drivers(self.admin, self.session)

        self.assertEqual([driver.id for driver in drivers], [self.driver.id])
        self.assertEqual(drivers[0].active_orders, 0)


if __name__ == "__main__":
    unittest.main()
