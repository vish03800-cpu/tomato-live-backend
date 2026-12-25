from rest_framework import serializers
from .models import CustomerOrder, OrderItem, User

class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)
    class Meta:
        model=User
        fields=("id","username","password","role")
    def create(self, validated_data):
        return User.objects.create_user(**validated_data)

class OrderItemInput(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    quantity = serializers.IntegerField(min_value=1, max_value=100)
    unit_price = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0)

class OrderCreateSerializer(serializers.Serializer):
    restaurant_id = serializers.IntegerField()
    drop_lat = serializers.FloatField(required=False, min_value=-90, max_value=90)
    drop_lng = serializers.FloatField(required=False, min_value=-180, max_value=180)
    items = OrderItemInput(many=True, allow_empty=False)
    def validate_items(self, value):
        if len(value) > 30: raise serializers.ValidationError("Maximum 30 line items.")
        return value

class StatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["ACCEPTED","READY","PICKED_UP","DELIVERED","CANCELLED"])

class LocationSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lng = serializers.FloatField(min_value=-180, max_value=180)

class EvalSerializer(serializers.Serializer):
    riders = serializers.IntegerField(min_value=0,max_value=500)
    restaurants = serializers.IntegerField(min_value=0,max_value=100)
    customers = serializers.IntegerField(min_value=0,max_value=500)
    near = LocationSerializer()
    rider_capacity = serializers.IntegerField(min_value=1,max_value=50,default=2)
