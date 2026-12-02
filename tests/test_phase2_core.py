from django.test import TestCase
from rest_framework.test import APIClient
from django.contrib.auth import get_user_model
from apps.farms.models import Farm, FarmMembership
from apps.accounts.models import Account, Membership, SupplierProfile
from apps.marketplace.models import Product, ProductListing, BulkOffer
from apps.group_orders.models import GroupOrder
from apps.credit.models import CreditProfile
from apps.ai_adviser.models import AIConversation, AIMessage
from apps.catalog.models import Unit
from django.utils import timezone
from datetime import timedelta

User = get_user_model()

class Phase2IsolationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user_a = User.objects.create_user(full_name='Test User A', email='farmerA@test.com', password='pass12345')
        self.user_b = User.objects.create_user(full_name='Test User B', email='farmerB@test.com', password='pass12345')
        
        self.account_a = Account.objects.create(name="Account A")
        self.account_b = Account.objects.create(name="Account B")
        
        Membership.objects.create(user=self.user_a, account=self.account_a, role='OWNER')
        Membership.objects.create(user=self.user_b, account=self.account_b, role='OWNER')
        
        self.farm_a = Farm.objects.create(account=self.account_a, name="Farm A")
        self.farm_b = Farm.objects.create(account=self.account_b, name="Farm B")
        
        FarmMembership.objects.create(user=self.user_a, farm=self.farm_a, role='OWNER')
        FarmMembership.objects.create(user=self.user_b, farm=self.farm_b, role='OWNER')

    def test_farm_isolation_marketplace(self):
        supplier_profile = SupplierProfile.objects.create(
            user=self.user_a, account=self.account_a, 
            business_name="Agro Supplies", onboarding_status='APPROVED'
        )
        Membership.objects.filter(user=self.user_a).update(role='SUPPLIER_OWNER')
        
        self.client.force_authenticate(user=self.user_a)
        unit = Unit.objects.create(name="Bag", abbreviation="bag")
        Product.objects.create(supplier=supplier_profile, name="Layer Mash", category='FEED', base_unit=unit)
        
        self.client.force_authenticate(user=self.user_b)
        self.assertFalse(CreditProfile.objects.filter(farm=self.farm_a).exists())
        
    def test_isolation_ai_chat(self):
        self.client.force_authenticate(user=self.user_a)
        conv = AIConversation.objects.create(user=self.user_a, farm=self.farm_a, title="Test")
        AIMessage.objects.create(conversation=conv, role='USER', content="What is my sales total?")
        
        self.client.force_authenticate(user=self.user_b)
        conversations = AIConversation.objects.filter(user=self.user_b, farm=self.farm_a)
        self.assertEqual(conversations.count(), 0)


class Phase2MarketplaceFlowTests(TestCase):
    def setUp(self):
        self.supplier_user = User.objects.create_user(full_name='Test Supplier', email='supplier@test.com', password='pass12345')
        self.farmer_user = User.objects.create_user(full_name='Test Farmer', email='farmer@test.com', password='pass12345')
        
        self.account = Account.objects.create(name="Main Account")
        Membership.objects.create(user=self.supplier_user, account=self.account, role='SUPPLIER_OWNER')
        Membership.objects.create(user=self.farmer_user, account=self.account, role='OWNER')
        
        self.farm = Farm.objects.create(account=self.account, name="Test Farm")
        FarmMembership.objects.create(user=self.farmer_user, farm=self.farm, role='OWNER')
        
        self.supplier_profile = SupplierProfile.objects.create(
            user=self.supplier_user, account=self.account, 
            business_name="Test Supplier", onboarding_status='APPROVED'
        )

    def test_full_group_order_flow(self):
        unit = Unit.objects.create(name="Bag", abbreviation="bag")
        product = Product.objects.create(supplier=self.supplier_profile, name="Feed", category='FEED', base_unit=unit)
        listing = ProductListing.objects.create(
            product=product, price_per_unit=100, stock_quantity=1000, 
            location="Lagos", available_from="2026-01-01", available_until="2026-12-31"
        )
        offer = BulkOffer.objects.create(
            listing=listing, target_quantity=500, min_threshold=100, 
            discounted_price_per_unit=80, expiry_date=timezone.now() + timedelta(days=30)
        )
        
        from apps.group_orders.services import GroupOrderService
        reservation = GroupOrderService.join_group_order(offer, self.farmer_user, self.farm, 150)
        
        self.assertEqual(reservation.status, 'RESERVED')
        self.assertEqual(reservation.quantity, 150)
        
        group_order = GroupOrder.objects.get(offer=offer)
        self.assertEqual(group_order.reserved_quantity, 150)
        self.assertEqual(group_order.status, 'THRESHOLD_MET')

