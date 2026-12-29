import simd
import Foundation

extension MitraGeometryBuilder {
    // A double-terminated, step-cut crystal. Offset crowns split the light into
    // unequal facets. A separate set of open vanes surrounds the central stone.
    static func crystal(vanes: Bool) -> MitraMeshData {
        var vertices: [MitraVertex] = []
        var indices: [UInt32] = []
        typealias Point = SIMD3<Float>
        let sides = 8
        let sector = Float.pi * 2 / Float(sides)
        func point(_ angle: Float, _ r: Float, _ y: Float) -> Point {
            Point(cos(angle) * r, y, sin(angle) * r)
        }
        func face(_ a: Point, _ b: Point, _ c: Point) {
            var n = simd_normalize(simd_cross(b-a, c-a))
            if simd_dot(n,a+b+c) < 0 { n = -n }
            let base = UInt32(vertices.count)
            for (i,p) in [a,b,c].enumerated() {
                let uv = SIMD2<Float>(i == 1 ? 1 : 0, i == 2 ? 1 : 0)
                vertices.append(MitraVertex(position: p, normal: n, uv: uv, meta: .zero))
            }
            indices += [base, base+1, base+2]
        }
        for i in 0..<sides {
            let a = Float(i)*sector + 0.13
            let b = a+sector
            if vanes {
                let peak = point(a,0.21,0.79)
                let tail = point(a,0.21,-0.79)
                let spine = point(a,0.699,0)
                let l = point(a-0.21,0.62,0.12)
                let r = point(a+0.21,0.62,-0.12)
                face(peak,l,spine); face(peak,spine,r)
                face(tail,l,spine); face(tail,spine,r)
            } else {
                let m = point(a,0.575,0)
                let next = point(b,0.575,0)
                for sign: Float in [-1,1] {
                    let u = point(a + sector*0.38,0.417,sign*0.35)
                    let v = point(b + sector*0.38,0.417,sign*0.35)
                    face(m,next,u)
                    face(u,v,next)
                    face(u,v,Point(0,sign*0.86,0))
                }
            }
        }
        return MitraMeshData(vertices: vertices, indices: indices)
    }

    // The same convex half spaces that bound the triangles also bound
    // the ray paths in the sapphire fragment shader.
    static func planes(of mesh: MitraMeshData) -> [SIMD4<Float>] {
        stride(from:0,to:mesh.vertices.count,by:3).map { i in
            let v = mesh.vertices[i]
            return SIMD4(v.normal,simd_dot(v.normal,v.position))
        }
    }

    // Lathed bearing caps with recessed hubs, fitted over each clamp.
    static func bearings(radius: Float, count: Int, lift: Float) -> MitraMeshData {
        typealias P = SIMD3<Float>
        var vs = [MitraVertex](), ids = [UInt32]()
        let lathe: [(Float,Float)] = [(0.052,0),(0.052,0.013),(0.044,0.020),(0.034,0.020),(0.029,0.011),(0.018,0.011),(0.014,0.015),(0,0.015)]
        for i in 0..<count {
            let angle = 2*Float.pi*Float(i)/Float(count)
            let origin = radius*P(cos(angle),0,sin(angle))
            for side: Float in [-1,1] {
                let up = P(0,side,0)
                for j in 1..<lathe.count {
                    let a = lathe[j-1], b = lathe[j]
                    for k in 0...32 {
                        let t = Float(k)/32, theta = t*2*Float.pi
                        let radial = P(cos(theta),0,sin(theta))
                        let n = simd_normalize(radial*(b.1-a.1)+up*(a.0-b.0))
                        let id = UInt32(vs.count)
                        for pair in [a,b] {
                            let pos = origin + radial*pair.0 + up*(lift+pair.1)
                            vs.append(MitraVertex(position:pos, normal:n, uv:SIMD2(t,pair.0*16),
                                meta:SIMD4(Float(i),0.5,angle,j == 7 ? 2 : 1)))
                        }
                        if k > 0 { ids += [id-2,id-1,id,id,id-1,id+1] }
                    }
                }
            }
        }
        return MitraMeshData(vertices:vs,indices:ids)
    }

    // Sweep a chamfered, recessed cross section through each arc. Separate
    // normals at each chamfer keep the specular edges crisp at grazing angles.
    static func race(radius: Float, width: Float, height: Float, modules: Int, gap: Float, resolution: Int) -> MitraMeshData {
        typealias P = SIMD3<Float>
        let section: [(Float,Float)] = [
            (-1,-0.64),(-0.82,-1),(0.82,-1),(1,-0.64),(1,0.64),(0.82,1),
            (0.34,1),(0.23,0.62),(-0.23,0.62),(-0.34,1),(-0.82,1),(-1,0.64)
        ]
        var vs: [MitraVertex] = []
        var ids: [UInt32] = []
        let step = 2 * Float.pi / Float(modules)
        let count = max(4, resolution/modules)
        for k in 0..<modules {
            let start = Float(k)*step
            let extent = step*(1-gap)
            func vertex(_ index: Int, _ angle: Float) -> P {
                let pair = section[index % section.count]
                let r = radius + width * pair.0
                return P(cos(angle)*r, height*pair.1, sin(angle)*r)
            }
            for j in section.indices {
                let base = UInt32(vs.count)
                let p = section[j], q = section[(j+1)%section.count]
                let nx = (q.1-p.1)*height, ny = (p.0-q.0)*width
                for n in 0...count {
                    let t = Float(n)/Float(count), theta = start + extent*t
                    let normal = simd_normalize(P(nx*cos(theta),ny,nx*sin(theta)))
                    for l in 0...1 {
                        let material: Float = j == 7 ? 2 : ([1,3,9,11].contains(j) ? 1 : 0)
                        let meta = SIMD4<Float>(Float(k),t,theta,material)
                        vs.append(MitraVertex(position: vertex(j+l,theta), normal: normal, uv: SIMD2(t,Float(l)), meta: meta))
                    }
                    if n > 0 {
                        let a = base + UInt32(2*n-2)
                        ids += [a,a+1,a+2,a+2,a+1,a+3]
                    }
                }
            }
            if gap > 0 {
                for end in [false,true] {
                    let theta = start + (end ? extent : 0)
                    let normal = P(-sin(theta),0,cos(theta)) * (end ? Float(1) : -1)
                    let center = P(radius*cos(theta),0,radius*sin(theta))
                    for j in section.indices {
                        let a = UInt32(vs.count)
                        for pos in [center,vertex(j,theta),vertex(j+1,theta)] {
                            vs.append(MitraVertex(position: pos, normal: normal, uv: .zero, meta: SIMD4(Float(k),0,theta,0)))
                        }
                        ids += [a,a+1,a+2]
                    }
                }
            }
        }
        return MitraMeshData(vertices:vs, indices:ids)
    }
}
