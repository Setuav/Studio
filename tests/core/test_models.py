"""Unit tests for core Environment, InertiaTensor, and Component models."""

from __future__ import annotations

import math
from copy import deepcopy
from typing import Any, cast

import pytest

from setuav_studio.api.contributions import ParameterField
from setuav_studio.model import (
    Component,
    Environment,
    InertiaTensor,
)

# ==============================================================================
# 1. Environment Tests
# ==============================================================================


def test_environment_isa_sea_level() -> None:
    env = Environment.isa(0.0)
    assert math.isclose(env.altitude_m, 0.0, abs_tol=1e-6)
    assert math.isclose(env.temperature_k, 288.15, rel_tol=1e-4)
    assert math.isclose(env.pressure_pa, 101325.0, rel_tol=1e-4)
    assert math.isclose(env.density_kg_m3, 1.225, rel_tol=1e-3)
    assert math.isclose(env.speed_of_sound_mps, 340.294, rel_tol=1e-3)


def test_environment_isa_altitude_decay() -> None:
    env_sl = Environment.isa(0.0)
    env_5k = Environment.isa(5000.0)

    assert env_5k.altitude_m == 5000.0
    assert env_5k.temperature_k < env_sl.temperature_k
    assert env_5k.pressure_pa < env_sl.pressure_pa
    assert env_5k.density_kg_m3 < env_sl.density_kg_m3


def test_environment_serialization_roundtrip() -> None:
    env = Environment(
        altitude_m=2000.0,
        temperature_k=275.15,
        pressure_pa=79500.0,
        density_kg_m3=1.006,
        speed_of_sound_mps=332.5,
    )
    raw = env.to_dict()
    restored = Environment.from_dict(raw)

    assert math.isclose(restored.altitude_m, 2000.0)
    assert math.isclose(restored.temperature_k, 275.15)
    assert math.isclose(restored.pressure_pa, 79500.0)
    assert math.isclose(restored.density_kg_m3, 1.006)
    assert math.isclose(restored.speed_of_sound_mps, 332.5)


# ==============================================================================
# 2. InertiaTensor Tests
# ==============================================================================


def test_inertia_tensor_matrix_representation() -> None:
    tensor = InertiaTensor(ixx=0.10, iyy=0.20, izz=0.30, ixy=0.01, ixz=0.02, iyz=0.03)
    mat = tensor.as_matrix()

    # Diagonal: positive moments
    assert math.isclose(mat[0][0], 0.10)
    assert math.isclose(mat[1][1], 0.20)
    assert math.isclose(mat[2][2], 0.30)

    # Off-diagonal: negative products of inertia
    assert math.isclose(mat[0][1], -0.01)
    assert math.isclose(mat[1][0], -0.01)
    assert math.isclose(mat[0][2], -0.02)
    assert math.isclose(mat[2][0], -0.02)
    assert math.isclose(mat[1][2], -0.03)
    assert math.isclose(mat[2][1], -0.03)


def test_inertia_tensor_roundtrip_conversions() -> None:
    mat = [
        [0.5, -0.05, -0.02],
        [-0.05, 0.8, -0.01],
        [-0.02, -0.01, 1.2],
    ]
    tensor = InertiaTensor.from_matrix(mat)
    assert math.isclose(tensor.ixx, 0.5)
    assert math.isclose(tensor.iyy, 0.8)
    assert math.isclose(tensor.izz, 1.2)
    assert math.isclose(tensor.ixy, 0.05)
    assert math.isclose(tensor.ixz, 0.02)
    assert math.isclose(tensor.iyz, 0.01)

    d = tensor.to_dict()
    from_dict_tensor = InertiaTensor.from_dict(d)
    assert math.isclose(from_dict_tensor.ixx, 0.5)
    assert math.isclose(from_dict_tensor.iyy, 0.8)
    assert math.isclose(from_dict_tensor.izz, 1.2)


# ==============================================================================
# 3. Component Core Lifecycle & Properties
# ==============================================================================


def test_a_component_is_read_by_its_properties() -> None:
    comp = Component(
        {"id": "motor-1", "name": "Main Motor", "type": "org.setuav.core:propulsor", "mass": 80}
    )
    assert (comp.id, comp.name, comp.type) == ("motor-1", "Main Motor", "org.setuav.core:propulsor")
    assert (comp.mass, comp.attach_to) == (80.0, None)
    assert Component({"id": "wing", "attach_to": "fuselage"}).attach_to == "fuselage"
    # Without a name it is called by its id.
    assert Component({"id": "servo-1"}).name == "servo-1"
    with pytest.raises(TypeError):
        _ = cast(Any, comp)["id"]


# ==============================================================================
# 4. Parameters and Dynamic Attribute Routing
# ==============================================================================


def test_component_parameters_and_attributes() -> None:
    comp = Component(
        {
            "id": "esc-1",
            "parameters": {
                "max_current": 60.0,
                "bec_voltage": 5.0,
                "geometry": {"fin_count": 8},
            },
        }
    )
    comp.raw_data["parameters"]["max_current"] = 80.0

    # __getattr__ parameter routing
    assert comp.max_current == 80.0
    assert comp.bec_voltage == 5.0
    # Nested geometry parameter routing
    assert comp.fin_count == 8

    # Non-existent attribute raises AttributeError
    with pytest.raises(AttributeError):
        _ = comp.non_existent_attribute


def test_wrapping_and_reading_a_component_leaves_its_data_as_it_is() -> None:
    data: dict[str, Any] = {"id": "pm", "type": "x", "parameters": {"geometry": {"a": {"b": 1}}}}
    before = deepcopy(data)
    comp = Component(data)

    assert (comp.mass, comp.anchor, comp.children) == (0.0, None, {})
    assert cast(Any, comp.parameters).geometry.a.b == 1, "readable by attribute"
    assert comp.geometry.a.b == 1
    comp.parameters["geometry"]["a"]["b"] = 2

    assert data == before, "a view: edits go through the API"


def test_component_profiles_routing() -> None:
    comp = Component(
        {
            "id": "wing",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {"chord": 300.0, "airfoil": "NACA0012"},
                        {"chord": 150.0, "airfoil": "NACA0010"},
                    ]
                }
            },
        }
    )
    assert len(comp.profiles) == 2
    assert math.isclose(comp.profiles[0].chord, 300.0)
    assert comp.profiles[0].airfoil == "NACA0012"

    assert math.isclose(comp.profiles[1].chord, 150.0)


# ==============================================================================
# 5. ParameterField Descriptors & Custom Subclasses
# ==============================================================================


class PropellerModel(Component):
    COMPONENT_TYPE = "org.setuav.propulsion:propeller"

    diameter = ParameterField(label="Diameter", unit="in", default=10.0)
    blade_pitch = ParameterField(label="Pitch", unit="in", default=4.5)
    blades = ParameterField(label="Blades", default=2)


def test_component_subclass_with_parameter_fields() -> None:
    assert [f.key for f in PropellerModel.get_fields()] == ["diameter", "blade_pitch", "blades"]
    assert PropellerModel.default_parameters() == {
        "diameter": 10.0,
        "blade_pitch": 4.5,
        "blades": 2,
    }

    prop = PropellerModel({"id": "prop-1", "parameters": {"diameter": 12.0}})
    assert prop.type == "org.setuav.propulsion:propeller"
    assert (prop.diameter, prop.blade_pitch, prop.blades) == (12.0, 4.5, 2)
