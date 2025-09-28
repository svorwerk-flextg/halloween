"""
SVG processing system for ChatterPi eyes.

This module converts SVG eye artwork into GPU-renderable meshes and textures,
providing efficient processing for embedded systems with caching and pre-computation.
"""

import logging
import hashlib
import pickle
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union, Any
from enum import Enum
import numpy as np
from xml.dom import minidom
import re
import math

try:
    from PIL import Image, ImageDraw
    import cairo
    import cairosvg
except ImportError as e:
    raise ImportError(f"Required dependencies missing: {e}. Install with: pip install pillow cairosvg pycairo")

try:
    import moderngl
except ImportError:
    moderngl = None  # Optional for mesh generation only

from svg.path import parse_path, Path as SVGPath, Line, CubicBezier, QuadraticBezier, Arc, Move, Close

logger = logging.getLogger(__name__)


class EyeComponent(Enum):
    """Eye component types in SVG."""
    IRIS = "iris"
    SCLERA = "sclera"
    UPPER_LID = "upper_lid"
    LOWER_LID = "lower_lid"
    PUPIL = "pupil"
    REFLECTION = "reflection"
    BLOOD_VESSELS = "blood_vessels"
    SHADOW = "shadow"
    HIGHLIGHT = "highlight"


@dataclass
class SVGTransform:
    """SVG transformation matrix."""
    matrix: np.ndarray = field(default_factory=lambda: np.eye(3))

    @classmethod
    def from_string(cls, transform_str: str) -> 'SVGTransform':
        """Parse SVG transform string."""
        transform = cls()

        # Parse different transform types
        if "matrix" in transform_str:
            match = re.search(r'matrix\(([-\d.]+),([-\d.]+),([-\d.]+),([-\d.]+),([-\d.]+),([-\d.]+)\)', transform_str)
            if match:
                a, b, c, d, e, f = map(float, match.groups())
                transform.matrix = np.array([
                    [a, c, e],
                    [b, d, f],
                    [0, 0, 1]
                ])

        if "translate" in transform_str:
            match = re.search(r'translate\(([-\d.]+)(?:,([-\d.]+))?\)', transform_str)
            if match:
                tx = float(match.group(1))
                ty = float(match.group(2)) if match.group(2) else 0
                transform.translate(tx, ty)

        if "scale" in transform_str:
            match = re.search(r'scale\(([-\d.]+)(?:,([-\d.]+))?\)', transform_str)
            if match:
                sx = float(match.group(1))
                sy = float(match.group(2)) if match.group(2) else sx
                transform.scale(sx, sy)

        if "rotate" in transform_str:
            match = re.search(r'rotate\(([-\d.]+)(?:,([-\d.]+),([-\d.]+))?\)', transform_str)
            if match:
                angle = float(match.group(1))
                cx = float(match.group(2)) if match.group(2) else 0
                cy = float(match.group(3)) if match.group(3) else 0
                transform.rotate(angle, cx, cy)

        return transform

    def translate(self, tx: float, ty: float):
        """Apply translation."""
        t = np.array([[1, 0, tx], [0, 1, ty], [0, 0, 1]])
        self.matrix = self.matrix @ t

    def scale(self, sx: float, sy: float):
        """Apply scaling."""
        s = np.array([[sx, 0, 0], [0, sy, 0], [0, 0, 1]])
        self.matrix = self.matrix @ s

    def rotate(self, angle: float, cx: float = 0, cy: float = 0):
        """Apply rotation around center."""
        rad = math.radians(angle)
        cos_a, sin_a = math.cos(rad), math.sin(rad)

        # Translate to origin, rotate, translate back
        t1 = np.array([[1, 0, -cx], [0, 1, -cy], [0, 0, 1]])
        r = np.array([[cos_a, -sin_a, 0], [sin_a, cos_a, 0], [0, 0, 1]])
        t2 = np.array([[1, 0, cx], [0, 1, cy], [0, 0, 1]])

        self.matrix = self.matrix @ (t1 @ r @ t2)

    def apply(self, points: np.ndarray) -> np.ndarray:
        """Apply transformation to points."""
        if points.shape[1] == 2:
            # Add homogeneous coordinate
            points = np.column_stack([points, np.ones(len(points))])

        transformed = (self.matrix @ points.T).T
        return transformed[:, :2]


@dataclass
class ColorStop:
    """Gradient color stop."""
    offset: float
    color: Tuple[float, float, float, float]  # RGBA normalized


@dataclass
class Gradient:
    """SVG gradient definition."""
    gradient_id: str
    gradient_type: str  # "linear" or "radial"
    stops: List[ColorStop]
    transform: Optional[SVGTransform] = None

    # Linear gradient specifics
    x1: float = 0.0
    y1: float = 0.0
    x2: float = 1.0
    y2: float = 0.0

    # Radial gradient specifics
    cx: float = 0.5
    cy: float = 0.5
    r: float = 0.5
    fx: Optional[float] = None
    fy: Optional[float] = None


@dataclass
class PathData:
    """Processed path data."""
    vertices: np.ndarray  # Nx2 array of vertices
    normals: Optional[np.ndarray] = None  # Nx2 array of normals
    uvs: Optional[np.ndarray] = None  # Nx2 array of UV coordinates
    indices: Optional[np.ndarray] = None  # Triangle indices
    closed: bool = False
    stroke_color: Optional[Tuple[float, float, float, float]] = None
    fill_color: Optional[Tuple[float, float, float, float]] = None
    stroke_width: float = 1.0
    component_type: Optional[EyeComponent] = None


@dataclass
class MeshData:
    """GPU-ready mesh data."""
    vertices: np.ndarray  # Nx3 array (x, y, z)
    normals: np.ndarray  # Nx3 array
    uvs: np.ndarray  # Nx2 array
    indices: np.ndarray  # Triangle indices
    bounds: Tuple[float, float, float, float]  # min_x, min_y, max_x, max_y


class SVGProcessor:
    """Process SVG files for eye rendering."""

    def __init__(self, cache_dir: Optional[Path] = None):
        """
        Initialize SVG processor.

        Args:
            cache_dir: Optional directory for caching processed data
        """
        self.cache_dir = cache_dir or Path.home() / ".chatterpi" / "svg_cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        # Component patterns for auto-detection
        self.component_patterns = {
            EyeComponent.IRIS: r"iris|eye_color",
            EyeComponent.SCLERA: r"sclera|white|eyeball",
            EyeComponent.UPPER_LID: r"upper_lid|top_lid|upper_eyelid",
            EyeComponent.LOWER_LID: r"lower_lid|bottom_lid|lower_eyelid",
            EyeComponent.PUPIL: r"pupil|center",
            EyeComponent.REFLECTION: r"reflection|glint|shine",
            EyeComponent.BLOOD_VESSELS: r"vessels|veins|blood",
            EyeComponent.SHADOW: r"shadow|shade",
            EyeComponent.HIGHLIGHT: r"highlight|bright"
        }

        # Tessellation settings
        self.bezier_steps = 32  # Steps for Bezier curve tessellation
        self.arc_steps = 32  # Steps for arc tessellation
        self.simplification_epsilon = 0.5  # Douglas-Peucker epsilon

        # Mesh generation settings
        self.triangulation_method = "earcut"  # or "delaunay"
        self.mesh_resolution = 64  # Vertices per edge for meshes

        # Gradients and patterns
        self.gradients: Dict[str, Gradient] = {}
        self.patterns: Dict[str, Any] = {}

    def process_svg_file(self, svg_path: Path,
                        target_resolution: Tuple[int, int] = (512, 512),
                        use_cache: bool = True) -> Dict[EyeComponent, MeshData]:
        """
        Process an SVG file into mesh data for each eye component.

        Args:
            svg_path: Path to SVG file
            target_resolution: Target texture resolution
            use_cache: Whether to use cached results

        Returns:
            Dictionary mapping eye components to mesh data
        """
        # Check cache
        cache_key = self._get_cache_key(svg_path, target_resolution)
        if use_cache:
            cached_data = self._load_from_cache(cache_key)
            if cached_data:
                logger.debug(f"Loaded cached SVG data for {svg_path}")
                return cached_data

        logger.info(f"Processing SVG file: {svg_path}")

        # Parse SVG
        dom = minidom.parse(str(svg_path))

        # Extract view box
        view_box = self._get_view_box(dom)

        # Parse gradients and styles
        self._parse_gradients(dom)

        # Process paths by component
        components = {}
        for element in dom.getElementsByTagName('path'):
            component_type = self._identify_component(element)
            if component_type:
                path_data = self._process_path(element, view_box)
                if path_data:
                    mesh_data = self._generate_mesh(path_data, component_type)
                    if component_type not in components:
                        components[component_type] = mesh_data
                    else:
                        # Merge with existing mesh for this component
                        components[component_type] = self._merge_meshes(
                            components[component_type], mesh_data
                        )

        # Process groups
        for element in dom.getElementsByTagName('g'):
            component_type = self._identify_component(element)
            if component_type:
                group_mesh = self._process_group(element, view_box, component_type)
                if group_mesh:
                    if component_type not in components:
                        components[component_type] = group_mesh
                    else:
                        components[component_type] = self._merge_meshes(
                            components[component_type], group_mesh
                        )

        # Save to cache
        if use_cache:
            self._save_to_cache(cache_key, components)

        return components

    def generate_texture_atlas(self,
                              components: Dict[EyeComponent, MeshData],
                              atlas_size: Tuple[int, int] = (2048, 2048)) -> Tuple[np.ndarray, Dict[EyeComponent, Tuple[float, float, float, float]]]:
        """
        Generate a texture atlas from component meshes.

        Args:
            components: Dictionary of eye components and their mesh data
            atlas_size: Size of the texture atlas

        Returns:
            Tuple of (atlas image array, UV regions for each component)
        """
        atlas = np.zeros((*atlas_size, 4), dtype=np.uint8)
        regions = {}

        # Simple packing algorithm (can be improved with better bin packing)
        current_x = 0
        current_y = 0
        row_height = 0
        padding = 4

        for component, mesh_data in components.items():
            # Calculate component size from bounds
            min_x, min_y, max_x, max_y = mesh_data.bounds
            width = int(max_x - min_x) + padding * 2
            height = int(max_y - min_y) + padding * 2

            # Check if it fits in current row
            if current_x + width > atlas_size[0]:
                current_x = 0
                current_y += row_height + padding
                row_height = 0

            # Check if it fits in atlas
            if current_y + height > atlas_size[1]:
                logger.warning(f"Component {component} doesn't fit in atlas")
                continue

            # Render component to texture region
            component_texture = self._render_component_texture(mesh_data, (width, height))

            # Copy to atlas
            atlas[current_y:current_y + height, current_x:current_x + width] = component_texture

            # Store UV region (normalized coordinates)
            regions[component] = (
                current_x / atlas_size[0],
                current_y / atlas_size[1],
                (current_x + width) / atlas_size[0],
                (current_y + height) / atlas_size[1]
            )

            # Update position
            current_x += width + padding
            row_height = max(row_height, height)

        return atlas, regions

    def tessellate_bezier(self, bezier: Union[CubicBezier, QuadraticBezier],
                         steps: Optional[int] = None) -> np.ndarray:
        """
        Tessellate a Bezier curve into line segments.

        Args:
            bezier: Bezier curve to tessellate
            steps: Number of steps (uses self.bezier_steps if None)

        Returns:
            Array of points along the curve
        """
        steps = steps or self.bezier_steps
        points = []

        for i in range(steps + 1):
            t = i / steps
            point = bezier.point(t)
            points.append([point.real, point.imag])

        return np.array(points)

    def simplify_path(self, points: np.ndarray, epsilon: Optional[float] = None) -> np.ndarray:
        """
        Simplify a path using Douglas-Peucker algorithm.

        Args:
            points: Array of points to simplify
            epsilon: Simplification threshold (uses self.simplification_epsilon if None)

        Returns:
            Simplified array of points
        """
        epsilon = epsilon or self.simplification_epsilon

        if len(points) < 3:
            return points

        # Find point with maximum distance from line between first and last
        dmax = 0
        index = 0

        for i in range(1, len(points) - 1):
            d = self._point_line_distance(points[i], points[0], points[-1])
            if d > dmax:
                index = i
                dmax = d

        # If max distance is greater than epsilon, recursively simplify
        if dmax > epsilon:
            # Recursive simplification
            rec_results1 = self.simplify_path(points[:index + 1], epsilon)
            rec_results2 = self.simplify_path(points[index:], epsilon)

            # Combine results (remove duplicate point at index)
            return np.vstack([rec_results1[:-1], rec_results2])
        else:
            # Return endpoints only
            return np.array([points[0], points[-1]])

    def generate_normal_map(self, mesh_data: MeshData,
                           size: Tuple[int, int] = (512, 512)) -> np.ndarray:
        """
        Generate a normal map from mesh data.

        Args:
            mesh_data: Mesh data to generate normal map from
            size: Size of the normal map

        Returns:
            Normal map as RGB array
        """
        normal_map = np.ones((*size, 3), dtype=np.float32)
        normal_map[:, :, 2] = 1.0  # Default to pointing out (Z=1)

        # Render normals to texture
        # This is a simplified version - a full implementation would
        # rasterize the mesh and interpolate normals

        # Convert normals from [-1, 1] to [0, 1] for RGB storage
        normal_map = (normal_map + 1.0) * 0.5
        normal_map = (normal_map * 255).astype(np.uint8)

        return normal_map

    def create_morph_sequence(self,
                            start_svg: Path,
                            end_svg: Path,
                            steps: int = 30) -> List[Dict[EyeComponent, MeshData]]:
        """
        Create a morph sequence between two SVG states.

        Args:
            start_svg: Starting SVG file
            end_svg: Ending SVG file
            steps: Number of interpolation steps

        Returns:
            List of mesh data for each frame
        """
        # Process both SVGs
        start_components = self.process_svg_file(start_svg)
        end_components = self.process_svg_file(end_svg)

        # Create interpolated frames
        frames = []
        for i in range(steps):
            t = i / (steps - 1)
            frame = {}

            for component in start_components.keys():
                if component in end_components:
                    # Interpolate between start and end
                    frame[component] = self._interpolate_meshes(
                        start_components[component],
                        end_components[component],
                        t
                    )
                else:
                    # Fade out component
                    frame[component] = self._fade_mesh(
                        start_components[component],
                        1.0 - t
                    )

            # Handle components only in end (fade in)
            for component in end_components.keys():
                if component not in start_components:
                    frame[component] = self._fade_mesh(
                        end_components[component],
                        t
                    )

            frames.append(frame)

        return frames

    def optimize_mesh(self, mesh_data: MeshData,
                     target_vertices: Optional[int] = None) -> MeshData:
        """
        Optimize mesh for GPU rendering.

        Args:
            mesh_data: Mesh to optimize
            target_vertices: Target vertex count (optional)

        Returns:
            Optimized mesh data
        """
        # Remove duplicate vertices
        unique_verts, inverse = np.unique(
            mesh_data.vertices,
            axis=0,
            return_inverse=True
        )

        # Remap indices
        new_indices = inverse[mesh_data.indices]

        # Update UVs and normals
        unique_uvs = mesh_data.uvs[inverse]
        unique_normals = mesh_data.normals[inverse]

        # Simplify if target vertex count specified
        if target_vertices and len(unique_verts) > target_vertices:
            # Implement mesh simplification (e.g., quadric error metrics)
            # This is a placeholder for a more complex algorithm
            pass

        return MeshData(
            vertices=unique_verts,
            normals=unique_normals,
            uvs=unique_uvs,
            indices=new_indices,
            bounds=mesh_data.bounds
        )

    # Private helper methods

    def _get_cache_key(self, svg_path: Path, resolution: Tuple[int, int]) -> str:
        """Generate cache key for SVG file."""
        content = svg_path.read_bytes()
        hash_obj = hashlib.md5()
        hash_obj.update(content)
        hash_obj.update(str(resolution).encode())
        return hash_obj.hexdigest()

    def _load_from_cache(self, cache_key: str) -> Optional[Dict[EyeComponent, MeshData]]:
        """Load processed data from cache."""
        cache_file = self.cache_dir / f"{cache_key}.pkl"
        if cache_file.exists():
            try:
                with open(cache_file, 'rb') as f:
                    return pickle.load(f)
            except Exception as e:
                logger.warning(f"Failed to load cache: {e}")
        return None

    def _save_to_cache(self, cache_key: str, data: Dict[EyeComponent, MeshData]):
        """Save processed data to cache."""
        cache_file = self.cache_dir / f"{cache_key}.pkl"
        try:
            with open(cache_file, 'wb') as f:
                pickle.dump(data, f)
        except Exception as e:
            logger.warning(f"Failed to save cache: {e}")

    def _get_view_box(self, dom: minidom.Document) -> Tuple[float, float, float, float]:
        """Extract view box from SVG."""
        svg_elements = dom.getElementsByTagName('svg')
        if svg_elements:
            svg = svg_elements[0]
            if svg.hasAttribute('viewBox'):
                parts = svg.getAttribute('viewBox').split()
                return tuple(map(float, parts))
        return (0, 0, 100, 100)  # Default view box

    def _parse_gradients(self, dom: minidom.Document):
        """Parse gradient definitions from SVG."""
        # Parse linear gradients
        for grad in dom.getElementsByTagName('linearGradient'):
            gradient = self._parse_linear_gradient(grad)
            if gradient:
                self.gradients[gradient.gradient_id] = gradient

        # Parse radial gradients
        for grad in dom.getElementsByTagName('radialGradient'):
            gradient = self._parse_radial_gradient(grad)
            if gradient:
                self.gradients[gradient.gradient_id] = gradient

    def _parse_linear_gradient(self, element) -> Optional[Gradient]:
        """Parse a linear gradient element."""
        grad_id = element.getAttribute('id')
        if not grad_id:
            return None

        gradient = Gradient(grad_id, "linear", [])

        # Parse coordinates
        if element.hasAttribute('x1'):
            gradient.x1 = float(element.getAttribute('x1'))
        if element.hasAttribute('y1'):
            gradient.y1 = float(element.getAttribute('y1'))
        if element.hasAttribute('x2'):
            gradient.x2 = float(element.getAttribute('x2'))
        if element.hasAttribute('y2'):
            gradient.y2 = float(element.getAttribute('y2'))

        # Parse stops
        for stop in element.getElementsByTagName('stop'):
            offset = float(stop.getAttribute('offset').rstrip('%')) / 100
            color = self._parse_color(stop.getAttribute('stop-color'))
            opacity = float(stop.getAttribute('stop-opacity') or 1.0)
            gradient.stops.append(ColorStop(offset, (*color, opacity)))

        return gradient

    def _parse_radial_gradient(self, element) -> Optional[Gradient]:
        """Parse a radial gradient element."""
        grad_id = element.getAttribute('id')
        if not grad_id:
            return None

        gradient = Gradient(grad_id, "radial", [])

        # Parse center and radius
        if element.hasAttribute('cx'):
            gradient.cx = float(element.getAttribute('cx'))
        if element.hasAttribute('cy'):
            gradient.cy = float(element.getAttribute('cy'))
        if element.hasAttribute('r'):
            gradient.r = float(element.getAttribute('r'))
        if element.hasAttribute('fx'):
            gradient.fx = float(element.getAttribute('fx'))
        if element.hasAttribute('fy'):
            gradient.fy = float(element.getAttribute('fy'))

        # Parse stops
        for stop in element.getElementsByTagName('stop'):
            offset = float(stop.getAttribute('offset').rstrip('%')) / 100
            color = self._parse_color(stop.getAttribute('stop-color'))
            opacity = float(stop.getAttribute('stop-opacity') or 1.0)
            gradient.stops.append(ColorStop(offset, (*color, opacity)))

        return gradient

    def _parse_color(self, color_str: str) -> Tuple[float, float, float]:
        """Parse SVG color string to RGB tuple."""
        if color_str.startswith('#'):
            # Hex color
            color_str = color_str[1:]
            if len(color_str) == 3:
                color_str = ''.join([c*2 for c in color_str])
            r = int(color_str[0:2], 16) / 255.0
            g = int(color_str[2:4], 16) / 255.0
            b = int(color_str[4:6], 16) / 255.0
            return (r, g, b)
        elif color_str.startswith('rgb'):
            # RGB color
            match = re.search(r'rgb\((\d+),\s*(\d+),\s*(\d+)\)', color_str)
            if match:
                r, g, b = map(int, match.groups())
                return (r/255.0, g/255.0, b/255.0)

        # Default to black
        return (0, 0, 0)

    def _identify_component(self, element) -> Optional[EyeComponent]:
        """Identify eye component from SVG element."""
        # Check ID attribute
        element_id = element.getAttribute('id').lower() if element.hasAttribute('id') else ''

        # Check class attribute
        element_class = element.getAttribute('class').lower() if element.hasAttribute('class') else ''

        # Check against patterns
        for component, pattern in self.component_patterns.items():
            if re.search(pattern, element_id) or re.search(pattern, element_class):
                return component

        return None

    def _process_path(self, element, view_box: Tuple[float, float, float, float]) -> Optional[PathData]:
        """Process a single path element."""
        d_attr = element.getAttribute('d')
        if not d_attr:
            return None

        try:
            svg_path = parse_path(d_attr)
        except Exception as e:
            logger.warning(f"Failed to parse path: {e}")
            return None

        # Convert path to vertices
        vertices = []
        current_pos = complex(0, 0)

        for segment in svg_path:
            if isinstance(segment, Move):
                current_pos = segment.end
                vertices.append([current_pos.real, current_pos.imag])
            elif isinstance(segment, Line):
                current_pos = segment.end
                vertices.append([current_pos.real, current_pos.imag])
            elif isinstance(segment, (CubicBezier, QuadraticBezier)):
                points = self.tessellate_bezier(segment)
                vertices.extend(points[1:])  # Skip first point (already added)
                current_pos = segment.end
            elif isinstance(segment, Arc):
                # Tessellate arc
                points = self._tessellate_arc(segment, self.arc_steps)
                vertices.extend(points[1:])
                current_pos = segment.end
            elif isinstance(segment, Close):
                # Path is closed
                pass

        if not vertices:
            return None

        vertices = np.array(vertices)

        # Apply transformation if present
        if element.hasAttribute('transform'):
            transform = SVGTransform.from_string(element.getAttribute('transform'))
            vertices = transform.apply(vertices)

        # Normalize to view box
        vertices[:, 0] = (vertices[:, 0] - view_box[0]) / view_box[2]
        vertices[:, 1] = (vertices[:, 1] - view_box[1]) / view_box[3]

        # Parse styling
        style = self._parse_style(element)

        return PathData(
            vertices=vertices,
            closed=isinstance(svg_path[-1], Close) if svg_path else False,
            stroke_color=style.get('stroke'),
            fill_color=style.get('fill'),
            stroke_width=style.get('stroke_width', 1.0)
        )

    def _process_group(self, element, view_box: Tuple[float, float, float, float],
                      component_type: EyeComponent) -> Optional[MeshData]:
        """Process a group element containing multiple paths."""
        meshes = []

        # Process all paths in the group
        for path_elem in element.getElementsByTagName('path'):
            path_data = self._process_path(path_elem, view_box)
            if path_data:
                path_data.component_type = component_type
                mesh = self._generate_mesh(path_data, component_type)
                if mesh:
                    meshes.append(mesh)

        # Merge all meshes
        if meshes:
            result = meshes[0]
            for mesh in meshes[1:]:
                result = self._merge_meshes(result, mesh)
            return result

        return None

    def _parse_style(self, element) -> Dict[str, Any]:
        """Parse style attributes from element."""
        style = {}

        # Parse fill
        if element.hasAttribute('fill'):
            fill = element.getAttribute('fill')
            if fill != 'none':
                if fill.startswith('url('):
                    # Reference to gradient
                    grad_id = fill[5:-1]  # Remove url(#...) wrapper
                    style['fill_gradient'] = grad_id
                else:
                    style['fill'] = self._parse_color(fill)

        # Parse stroke
        if element.hasAttribute('stroke'):
            stroke = element.getAttribute('stroke')
            if stroke != 'none':
                style['stroke'] = self._parse_color(stroke)

        # Parse stroke width
        if element.hasAttribute('stroke-width'):
            style['stroke_width'] = float(element.getAttribute('stroke-width'))

        # Parse opacity
        if element.hasAttribute('opacity'):
            style['opacity'] = float(element.getAttribute('opacity'))

        return style

    def _generate_mesh(self, path_data: PathData, component_type: EyeComponent) -> Optional[MeshData]:
        """Generate mesh from path data."""
        vertices = path_data.vertices

        if len(vertices) < 3:
            return None

        # Triangulate the path
        if path_data.closed:
            # Triangulate closed path
            indices = self._triangulate_polygon(vertices)
        else:
            # Create strip for open path
            indices = self._create_line_strip(vertices, path_data.stroke_width)

        if indices is None or len(indices) == 0:
            return None

        # Add Z coordinate (0 for 2D)
        vertices_3d = np.column_stack([vertices, np.zeros(len(vertices))])

        # Generate normals (pointing out of screen for 2D)
        normals = np.zeros_like(vertices_3d)
        normals[:, 2] = 1.0

        # Generate UVs (map vertices to [0, 1] range)
        min_x, min_y = vertices.min(axis=0)
        max_x, max_y = vertices.max(axis=0)
        uvs = (vertices - [min_x, min_y]) / [max_x - min_x, max_y - min_y]

        return MeshData(
            vertices=vertices_3d,
            normals=normals,
            uvs=uvs,
            indices=indices,
            bounds=(min_x, min_y, max_x, max_y)
        )

    def _triangulate_polygon(self, vertices: np.ndarray) -> Optional[np.ndarray]:
        """Triangulate a polygon using ear clipping algorithm."""
        # Simple ear clipping implementation
        # For production, consider using a library like triangle or earcut

        n = len(vertices)
        if n < 3:
            return None

        indices = []
        vertex_indices = list(range(n))

        while len(vertex_indices) > 3:
            # Find an ear
            ear_found = False
            for i in range(len(vertex_indices)):
                prev_idx = vertex_indices[(i - 1) % len(vertex_indices)]
                curr_idx = vertex_indices[i]
                next_idx = vertex_indices[(i + 1) % len(vertex_indices)]

                # Check if this is an ear
                if self._is_ear(vertices, prev_idx, curr_idx, next_idx, vertex_indices):
                    # Add triangle
                    indices.extend([prev_idx, curr_idx, next_idx])
                    # Remove current vertex
                    vertex_indices.remove(curr_idx)
                    ear_found = True
                    break

            if not ear_found:
                # Fallback: just create a fan from first vertex
                for i in range(1, len(vertex_indices) - 1):
                    indices.extend([vertex_indices[0], vertex_indices[i], vertex_indices[i + 1]])
                break

        # Add final triangle
        if len(vertex_indices) == 3:
            indices.extend(vertex_indices)

        return np.array(indices, dtype=np.uint32).reshape(-1, 3)

    def _is_ear(self, vertices: np.ndarray, prev_idx: int, curr_idx: int,
               next_idx: int, vertex_indices: List[int]) -> bool:
        """Check if a vertex forms an ear in the polygon."""
        # Check if triangle is counter-clockwise
        v0 = vertices[prev_idx]
        v1 = vertices[curr_idx]
        v2 = vertices[next_idx]

        area = (v1[0] - v0[0]) * (v2[1] - v0[1]) - (v2[0] - v0[0]) * (v1[1] - v0[1])
        if area <= 0:
            return False

        # Check if any other vertex is inside the triangle
        for idx in vertex_indices:
            if idx in [prev_idx, curr_idx, next_idx]:
                continue
            if self._point_in_triangle(vertices[idx], v0, v1, v2):
                return False

        return True

    def _point_in_triangle(self, p: np.ndarray, v0: np.ndarray,
                          v1: np.ndarray, v2: np.ndarray) -> bool:
        """Check if a point is inside a triangle."""
        def sign(p1, p2, p3):
            return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])

        d1 = sign(p, v0, v1)
        d2 = sign(p, v1, v2)
        d3 = sign(p, v2, v0)

        has_neg = (d1 < 0) or (d2 < 0) or (d3 < 0)
        has_pos = (d1 > 0) or (d2 > 0) or (d3 > 0)

        return not (has_neg and has_pos)

    def _create_line_strip(self, vertices: np.ndarray, width: float) -> Optional[np.ndarray]:
        """Create a triangle strip for a line with given width."""
        if len(vertices) < 2:
            return None

        # Calculate perpendicular offsets for each vertex
        offsets = []
        for i in range(len(vertices)):
            if i == 0:
                # First vertex
                direction = vertices[1] - vertices[0]
            elif i == len(vertices) - 1:
                # Last vertex
                direction = vertices[i] - vertices[i - 1]
            else:
                # Middle vertices
                direction = vertices[i + 1] - vertices[i - 1]

            # Normalize and rotate 90 degrees
            length = np.linalg.norm(direction)
            if length > 0:
                direction = direction / length
                perpendicular = np.array([-direction[1], direction[0]]) * width / 2
                offsets.append(perpendicular)
            else:
                offsets.append(np.array([0, 0]))

        # Create triangle strip indices
        indices = []
        for i in range(len(vertices) - 1):
            # Two triangles for each segment
            base_idx = i * 2
            indices.extend([
                base_idx, base_idx + 1, base_idx + 2,
                base_idx + 1, base_idx + 3, base_idx + 2
            ])

        return np.array(indices, dtype=np.uint32).reshape(-1, 3)

    def _merge_meshes(self, mesh1: MeshData, mesh2: MeshData) -> MeshData:
        """Merge two meshes into one."""
        # Combine vertices
        vertices = np.vstack([mesh1.vertices, mesh2.vertices])
        normals = np.vstack([mesh1.normals, mesh2.normals])
        uvs = np.vstack([mesh1.uvs, mesh2.uvs])

        # Offset indices for second mesh
        offset = len(mesh1.vertices)
        indices2_offset = mesh2.indices + offset
        indices = np.vstack([mesh1.indices, indices2_offset])

        # Update bounds
        min_x = min(mesh1.bounds[0], mesh2.bounds[0])
        min_y = min(mesh1.bounds[1], mesh2.bounds[1])
        max_x = max(mesh1.bounds[2], mesh2.bounds[2])
        max_y = max(mesh1.bounds[3], mesh2.bounds[3])

        return MeshData(
            vertices=vertices,
            normals=normals,
            uvs=uvs,
            indices=indices,
            bounds=(min_x, min_y, max_x, max_y)
        )

    def _interpolate_meshes(self, mesh1: MeshData, mesh2: MeshData, t: float) -> MeshData:
        """Interpolate between two meshes."""
        # Ensure meshes have same vertex count (resample if needed)
        if len(mesh1.vertices) != len(mesh2.vertices):
            # Resample to match vertex counts
            # This is a simplified approach - better methods exist
            target_count = max(len(mesh1.vertices), len(mesh2.vertices))
            mesh1 = self._resample_mesh(mesh1, target_count)
            mesh2 = self._resample_mesh(mesh2, target_count)

        # Linear interpolation
        vertices = mesh1.vertices * (1 - t) + mesh2.vertices * t
        normals = mesh1.normals * (1 - t) + mesh2.normals * t
        normals = normals / np.linalg.norm(normals, axis=1, keepdims=True)  # Renormalize
        uvs = mesh1.uvs * (1 - t) + mesh2.uvs * t

        # Use indices from first mesh
        indices = mesh1.indices

        # Interpolate bounds
        bounds = tuple(
            mesh1.bounds[i] * (1 - t) + mesh2.bounds[i] * t
            for i in range(4)
        )

        return MeshData(
            vertices=vertices,
            normals=normals,
            uvs=uvs,
            indices=indices,
            bounds=bounds
        )

    def _fade_mesh(self, mesh: MeshData, alpha: float) -> MeshData:
        """Apply fade effect to mesh (for alpha blending)."""
        # This would typically be handled in the shader
        # Here we just return the mesh with metadata
        faded_mesh = MeshData(
            vertices=mesh.vertices.copy(),
            normals=mesh.normals.copy(),
            uvs=mesh.uvs.copy(),
            indices=mesh.indices.copy(),
            bounds=mesh.bounds
        )
        # Could add an alpha channel or metadata here
        return faded_mesh

    def _resample_mesh(self, mesh: MeshData, target_count: int) -> MeshData:
        """Resample mesh to have target vertex count."""
        # Simple linear resampling - better methods exist
        current_count = len(mesh.vertices)

        if current_count == target_count:
            return mesh

        # Create indices for interpolation
        old_indices = np.linspace(0, current_count - 1, current_count)
        new_indices = np.linspace(0, current_count - 1, target_count)

        # Interpolate vertices
        vertices = np.zeros((target_count, 3))
        for i in range(3):
            vertices[:, i] = np.interp(new_indices, old_indices, mesh.vertices[:, i])

        # Interpolate normals and renormalize
        normals = np.zeros((target_count, 3))
        for i in range(3):
            normals[:, i] = np.interp(new_indices, old_indices, mesh.normals[:, i])
        normals = normals / np.linalg.norm(normals, axis=1, keepdims=True)

        # Interpolate UVs
        uvs = np.zeros((target_count, 2))
        for i in range(2):
            uvs[:, i] = np.interp(new_indices, old_indices, mesh.uvs[:, i])

        # Regenerate indices (simple triangle fan for now)
        indices = []
        for i in range(target_count - 2):
            indices.append([0, i + 1, i + 2])
        indices = np.array(indices, dtype=np.uint32)

        return MeshData(
            vertices=vertices,
            normals=normals,
            uvs=uvs,
            indices=indices,
            bounds=mesh.bounds
        )

    def _render_component_texture(self, mesh_data: MeshData, size: Tuple[int, int]) -> np.ndarray:
        """Render a component to a texture."""
        # Create a simple rasterization of the mesh
        # For production, use proper OpenGL or Cairo rendering

        texture = np.zeros((*size, 4), dtype=np.uint8)

        # Simple fill for demonstration
        # In production, properly rasterize the triangles
        texture[:, :] = [255, 255, 255, 255]  # White fill

        return texture

    def _tessellate_arc(self, arc: Arc, steps: int) -> np.ndarray:
        """Tessellate an SVG arc into line segments."""
        points = []
        for i in range(steps + 1):
            t = i / steps
            point = arc.point(t)
            points.append([point.real, point.imag])
        return np.array(points)

    def _point_line_distance(self, point: np.ndarray, line_start: np.ndarray, line_end: np.ndarray) -> float:
        """Calculate perpendicular distance from point to line."""
        line_vec = line_end - line_start
        point_vec = point - line_start
        line_len = np.linalg.norm(line_vec)

        if line_len == 0:
            return np.linalg.norm(point_vec)

        line_unitvec = line_vec / line_len
        point_vec_scaled = point_vec / line_len

        t = np.dot(line_unitvec, point_vec_scaled)
        t = max(0.0, min(1.0, t))

        nearest = line_vec * t
        dist = np.linalg.norm(point_vec - nearest)

        return dist


def convert_for_gpu(mesh_data: MeshData, ctx: Optional[moderngl.Context] = None) -> Dict[str, Any]:
    """
    Convert mesh data to GPU-ready format.

    Args:
        mesh_data: Mesh data to convert
        ctx: Optional ModernGL context for creating buffers

    Returns:
        Dictionary with vertex buffer data and optionally GPU buffers
    """
    # Flatten data for GPU upload
    vertex_data = np.column_stack([
        mesh_data.vertices,
        mesh_data.normals,
        mesh_data.uvs
    ]).astype(np.float32).flatten()

    index_data = mesh_data.indices.astype(np.uint32).flatten()

    result = {
        'vertex_data': vertex_data,
        'index_data': index_data,
        'vertex_count': len(mesh_data.vertices),
        'index_count': len(index_data),
        'bounds': mesh_data.bounds
    }

    # Create GPU buffers if context provided
    if ctx:
        result['vertex_buffer'] = ctx.buffer(vertex_data.tobytes())
        result['index_buffer'] = ctx.buffer(index_data.tobytes())

    return result


# Example usage and testing
if __name__ == "__main__":
    # Example: Process an SVG file
    processor = SVGProcessor()

    # Process SVG file
    svg_path = Path("eye_artwork.svg")
    if svg_path.exists():
        components = processor.process_svg_file(svg_path)

        # Generate texture atlas
        atlas, regions = processor.generate_texture_atlas(components)

        # Convert meshes for GPU
        for component, mesh in components.items():
            gpu_data = convert_for_gpu(mesh)
            print(f"Component {component}: {gpu_data['vertex_count']} vertices, {gpu_data['index_count']} indices")

        print(f"Generated texture atlas: {atlas.shape}")
        print(f"UV regions: {regions}")
    else:
        print("Example SVG file not found. Create 'eye_artwork.svg' to test.")

    # Example: Create morph sequence
    start_svg = Path("eye_open.svg")
    end_svg = Path("eye_closed.svg")
    if start_svg.exists() and end_svg.exists():
        frames = processor.create_morph_sequence(start_svg, end_svg, steps=30)
        print(f"Generated {len(frames)} morph frames")