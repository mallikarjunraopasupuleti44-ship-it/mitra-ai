import Foundation
import Metal

enum MitraShaderLibrary {
    static func loadLibrary(device: MTLDevice) throws -> MTLLibrary {
        if let url = Bundle.main.url(forResource: "MitraShaders", withExtension: "metallib"),
           let compiled = try? device.makeLibrary(URL: url) {
            return compiled
        }
        return try device.makeLibrary(source: embeddedSource, options: nil)
    }

    static let embeddedSource = #"""
    #include <metal_stdlib>
    using namespace metal;

    struct MitraVertexIn {
        float3 position [[attribute(0)]];
        float3 normal   [[attribute(1)]];
        float2 uv       [[attribute(2)]];
        float4 meta     [[attribute(3)]];
    };

    struct MitraUniforms {
        float4x4 viewProjectionMatrix;
        float4x4 modelMatrix;
        float4x4 normalMatrix;
        float4 cameraPosition;
        float4 primaryColor;
        float4 secondaryColor;
        float4 paramsA; // x: time, y: audioAmp, z: glowStrength, w: coreIntensity
        float4 paramsB; // x: scanAngle, y: scanActive, z: pulseBoost, w: layerFlag
    };

    struct SphereOut {
        float4 position [[position]];
        float3 worldPos;
        float3 worldNormal;
        float3 localPos;
        float2 uv;
    };

    struct RingOut {
        float4 position [[position]];
        float3 worldPos;
        float3 worldNormal;
        float2 uv;
        float4 meta;
    };

    struct ParticleVertexIn {
        float4 positionSize; // xyz = worldPos, w = pointSize
        float4 color;
    };

    struct ParticleOut {
        float4 position [[position]];
        float pointSize [[point_size]];
        float4 color;
        float depthFade;
    };

    struct TrailOut {
        float4 position [[position]];
        float4 color;
    };

    // ACES Filmic Tone Mapping for cinematic luminance without color blowout
    inline float3 acesToneMap(float3 x) {
        float a = 2.51f;
        float b = 0.03f;
        float c = 2.43f;
        float d = 0.59f;
        float e = 0.14f;
        return clamp((x * (a * x + b)) / (x * (c * x + d) + e), 0.0f, 1.0f);
    }

    // Multi-octave 3D gyroid interference field for inner plasma filaments & holographic contours
    inline float gyroidField(float3 p, float t) {
        float3 q = p * 3.8 + float3(t * 0.42, -t * 0.29, t * 0.24);
        float g1 = dot(sin(q), cos(q.yzx));
        float3 q2 = p * 7.6 - float3(t * 0.62, t * 0.38, -t * 0.48);
        float g2 = dot(sin(q2), cos(q2.zxy));
        float3 q3 = p * 14.5 + float3(-t * 0.31, t * 0.55, t * 0.22);
        float g3 = dot(sin(q3), cos(q3.yzx));
        return g1 * 0.55 + g2 * 0.30 + g3 * 0.15;
    }

    vertex SphereOut coreSphereVertex(
        MitraVertexIn in [[stage_in]],
        constant MitraUniforms &u [[buffer(1)]]
    ) {
        SphereOut out;
        float t = u.paramsA.x;
        float audio = u.paramsA.y;
        float layer = u.paramsB.w; // 0 = inner plasma core, 1 = outer holographic field, 2 = geodesic facets

        float disp = layer == 1.0 ? 1.0 + 0.004 * sin(6.0*in.position.y + t) : 1.0 + audio * 0.045;
        float3 localDisplaced = in.position * disp;
        float4 worldPos = u.modelMatrix * float4(localDisplaced, 1.0);
        out.position = u.viewProjectionMatrix * worldPos;
        out.worldPos = worldPos.xyz;
        out.worldNormal = normalize((u.normalMatrix * float4(in.normal, 0.0)).xyz);
        out.localPos = localDisplaced;
        out.uv = in.uv;
        return out;
    }

    // Analytic studio lights. The narrow strip lights run across both
    // materials so the reflections stay registered when orbiting.
    inline float sq(float v) { return v*v; }
    inline float3 studio(float3 r) {
        float soft = exp(-sq((r.y+0.32)*6.0));
        float key = exp(-sq((r.x+0.49+r.y*0.34)*10.0));
        float edge = exp(-sq((r.y-0.56+r.x*0.18)*29.0));
        float kicker = pow(saturate(dot(r, normalize(float3(0.82,-0.38,0.27)))), 19.0);
        return float3(0.021,0.046,0.098) + float3(0.29,0.54,0.93)*(0.37*soft+1.72*kicker)
            + float3(0.86,0.92,1.0)*(1.75*key+2.3*edge+0.32*saturate(r.y));
    }

    // Cook–Torrance specular with a GGX normal distribution and Smith visibility.
    inline float3 titanium(float3 n, float3 v, float3 l, float roughness) {
        float3 h = normalize(l+v);
        float nl = saturate(dot(n,l)), nv = max(0.001,dot(n,v)), nh = saturate(dot(n,h));
        float a2 = sq(sq(roughness));
        float D = a2/(M_PI_F*sq(nh*nh*(a2-1.0)+1.0));
        float G = 0.5/max(0.001,nl*sqrt(nv*nv*(1.0-a2)+a2)+nv*sqrt(nl*nl*(1.0-a2)+a2));
        float3 F = mix(float3(0.54,0.56,0.61),float3(1.0),pow(1.0-saturate(dot(v,h)),5.0));
        return F*D*G*nl;
    }

    fragment float4 coreSphereFragment(
        SphereOut in [[stage_in]],
        constant MitraUniforms &u [[buffer(1)]],
        const device float4 *planes [[buffer(2)]]
    ) {
        float t = u.paramsA.x;
        float audio = u.paramsA.y;
        float glow = u.paramsA.z;
        float intensity = u.paramsA.w;
        float pulse = u.paramsB.z;
        float layer = u.paramsB.w;

        float3 N = normalize(in.worldNormal);
        float3 V = normalize(u.cameraPosition.xyz - in.worldPos);
        float facing = saturate(abs(dot(N,V)));
        float3 ice = float3(0.86,0.978,1.0);
        float3 cyan = u.primaryColor.rgb;
        float3 pos = in.localPos;
        float front = exp(-58.0 * pow(abs(length(pos) - u.primaryColor.a),2.0));
        if (layer == 1.0) {
            // Thin grazing field. The interference lines are confined to the rim.
            float v = in.uv.y * 176.0 + sin(in.uv.x * 37.7 + t) * 2.8;
            float contour = smoothstep(0.89,0.995,cos(v));
            float rim = pow(1.0 - facing, 3.5);
            float sheen = (rim * 0.30 + contour * 0.026) * (0.35 + 0.65 * glow + audio);
            return float4(mix(cyan,ice,rim), saturate(sheen + front * 0.27));
        }

        float3 bary = float3(in.uv,1.0-in.uv.x-in.uv.y);
        float3 edges = smoothstep(float3(0.0),max(float3(0.00001),fwidth(bary)*0.94),bary);
        float seam = 1.0-min(min(edges.x,edges.y),edges.z);
        float3 surface = studio(reflect(-V,N));
        if (layer < 0.5) {
            float rim = pow(1.0-facing,3.0);
            return float4(acesToneMap((surface+0.35*cyan)*intensity),0.025+0.29*seam+0.13*rim);
        }
        if (dot(N,V)<0) discard_fragment();
        float3x3 basis = float3x3(u.modelMatrix[0].xyz,u.modelMatrix[1].xyz,u.modelMatrix[2].xyz);
        const float ior = 1.765;
        float3 ray = transpose(basis)*refract(-V,N,1.0/ior);
        float3 p = pos/(1.0+0.045*audio);
        float3 energy = float3(0);
        float3 absorb = float3(1);
        for (int bounce=0; bounce<3; ++bounce) {
            float d = 5.0;
            float3 normal = float3(0,1,0);
            for (int k=0;k<48;++k) {
                float4 plane = planes[k];
                float denom = dot(ray,plane.xyz);
                float hit = (plane.w-dot(plane.xyz,p))/max(denom,0.00001);
                if (denom>0.0001 && hit>0.0001 && hit<d) { d=hit; normal=plane.xyz; }
            }
            float3 mid = p + ray*clamp(dot(-p,ray),0.0,d);
            float light = exp(-length(mid)*(10.0-2.1*audio));
            float filament = pow(saturate(1.0-abs(gyroidField(mid*1.65,t*0.22))*3.3),5.0);
            energy += absorb*(float3(0.01,0.31,1.0)*(0.048+0.30*filament+light*2.8)+ice*light*light*2.0);
            p += d*ray;
            absorb *= exp(-float3(3.7,1.8,0.42)*d);
            float3 exitRay = refract(ray,-normal,ior);
            if (dot(exitRay,exitRay)>0.1) {
                energy += absorb*studio(basis*exitRay)*2.8;
                break;
            }
            ray = reflect(ray,normal);
            energy += absorb*studio(basis*ray)*0.44;
        }
        float fresnel = 0.077+0.923*pow(1.0-facing,5.0);
        float fire = exp(-length(cross(in.worldPos,V))*(12.5-2.4*audio));
        float3 col = mix(energy,surface,fresnel);
        col += (cyan*1.5+ice*fire*7.5)*fire*(1.0+2.2*audio+pulse);
        col += cyan*(front+pulse*0.14) + seam*(ice*0.32+surface*0.7);
        return float4(acesToneMap(col*intensity*1.42),1.0);
    }

    vertex RingOut ringVertex(
        MitraVertexIn in [[stage_in]],
        constant MitraUniforms &u [[buffer(1)]]
    ) {
        RingOut out;
        float audio = u.paramsA.y;
        float layer = u.paramsB.w;

        float radialScale = 1.0 + audio * (layer == 2.0 ? 0.05 : (layer == 1.0 ? 0.025 : 0.015));
        float3 scaled = in.position * float3(radialScale, 1.0, radialScale);

        float4 worldPos = u.modelMatrix * float4(scaled, 1.0);
        out.position = u.viewProjectionMatrix * worldPos;
        out.worldPos = worldPos.xyz;
        out.worldNormal = normalize((u.normalMatrix * float4(in.normal, 0.0)).xyz);
        out.uv = in.uv;
        out.meta = in.meta;
        return out;
    }

    fragment float4 ringFragment(
        RingOut in [[stage_in]],
        constant MitraUniforms &u [[buffer(1)]]
    ) {
        float t = u.paramsA.x;
        float audio = u.paramsA.y;
        float glow = u.paramsA.z;
        float intensity = u.paramsA.w;
        float scanAngle = u.paramsB.x;
        float scanActive = u.paramsB.y;
        float pulseBoost = u.paramsB.z;
        float layer = u.paramsB.w;

        float3 N = normalize(in.worldNormal);
        float3 V = normalize(u.cameraPosition.xyz - in.worldPos);
        float fresnel = pow(1.0 - max(dot(N, V), 0.0), 2.2);

        float3 R = reflect(-V, N);
        float theta = in.meta.z;
        float3 silver = float3(0.81,0.90,0.99);
        float3 trace = u.primaryColor.rgb;
        float front = exp(-62.0 * pow(abs(length(in.worldPos) - u.primaryColor.a),2.0));
        float sweep = pow(max(0.0,cos(theta - scanAngle)),18.0) * scanActive;
        float charge = (theta / 6.2831853 < u.secondaryColor.a) ? 0.85 : 0.0;
        float3 L = normalize(float3(-0.52,0.82,0.43));
        float directional = 0.55 + 0.45*cos(theta*3.0 + 0.8);
        float grain = sin(in.uv.y*98.0+0.32*sin(theta*9.0));
        float brushed = 1.0+0.06*grain;
        float roughness = 0.31 + 0.045*grain;
        float3 alloy = studio(R)*(0.48+0.25*fresnel) + titanium(N,V,L,roughness)*0.87;
        alloy += titanium(N,V,normalize(float3(0.89,-0.4,0.22)),0.36)*float3(0.24,0.48,0.86);
        // The suspended stone occludes the key and emits light onto inward bevels.
        float3 toStone = -in.worldPos;
        float shadow = smoothstep(0.36,0.79,length(cross(toStone,L)));
        if (dot(toStone,L)>0.0) alloy *= mix(0.28,1.0,shadow);
        alloy += trace*(0.17+audio*0.39)*saturate(dot(N,normalize(toStone)))/dot(toStone,toStone);
        float lit = 0.11*glow + front * 1.6 + sweep + 0.38 * audio;
        float3 color = alloy*brushed;
        if (layer == 4.0) {
            return float4(mix(silver,trace,0.26) * (0.58 + in.meta.y * 0.45 + lit), 0.39 + in.meta.y*0.54);
        }
        if (layer == 5.0) {
            color = float3(0.066,0.86,1.0) * (1.59 + charge + lit + 0.17*sin(theta*3.0-t*1.4));
        } else if (layer == 6.0) {
            float d = distance(in.uv,float2(0.5));
            color = mix(alloy*1.55, float3(0.025,0.05,0.08), 1.0 - smoothstep(0.24,0.29,d));
            color += trace*(1.0 - smoothstep(0.06,0.15,d))*1.6;
        } else if (in.meta.w > 1.5) {
            float litSection = smoothstep(0.03,0.09,in.meta.y)*smoothstep(0.03,0.09,1.0-in.meta.y);
            float lane = smoothstep(0.0,0.21,in.uv.y)*smoothstep(0.0,0.21,1.0-in.uv.y);
            color = float3(0.01,0.018,0.028) + mix(trace,float3(0.025,0.82,1),0.74) * litSection * lane * (1.62 + charge + lit + pulseBoost*0.38);
        } else {
            float etch = smoothstep(0.55,0.96,cos(theta*192.0)) * (1.0 - smoothstep(0.2,1.0,in.uv.y));
            float beveled = in.meta.w > 0.5 ? 1.58 : 0.73;
            float tone = layer == 2.0 ? 0.55 + 0.40 * directional : 1.0;
            color *= beveled * tone * (1.0 - 0.64*etch);
            color += trace * (lit * 0.68 + 0.045*directional);
        }
        return float4(acesToneMap(color*intensity*1.15),1.0);
    }

    vertex ParticleOut particleVertex(
        const device ParticleVertexIn *particles [[buffer(0)]],
        constant MitraUniforms &u [[buffer(1)]],
        uint vid [[vertex_id]]
    ) {
        ParticleOut out;
        ParticleVertexIn p = particles[vid];
        float4 worldPos = float4(p.positionSize.xyz, 1.0);
        out.position = u.viewProjectionMatrix * worldPos;
        float dist = length(u.cameraPosition.xyz - worldPos.xyz);
        out.pointSize = clamp(p.positionSize.w * (5.2 / max(1.5, dist)), 2.0, 16.0);
        out.color = p.color;
        out.depthFade = clamp(1.0 - (dist - 3.2) * 0.11, 0.38, 1.0);
        return out;
    }

    fragment float4 particleFragment(
        ParticleOut in [[stage_in]],
        float2 pointCoord [[point_coord]]
    ) {
        float2 c = pointCoord - float2(0.5);
        float r = length(c) * 2.0;
        if (r > 1.0) discard_fragment();
        float core = exp(-r * r * 6.5);
        float halo = pow(max(0.0, 1.0 - r), 2.8) * 0.35;
        float intensity = (core + halo) * in.depthFade;
        float3 col = acesToneMap(in.color.rgb * intensity * 1.25);
        return float4(col, clamp(in.color.a * intensity, 0.0, 1.0));
    }

    vertex TrailOut trailVertex(
        const device ParticleVertexIn *verts [[buffer(0)]],
        constant MitraUniforms &u [[buffer(1)]],
        uint vid [[vertex_id]]
    ) {
        TrailOut out;
        ParticleVertexIn v = verts[vid];
        out.position = u.viewProjectionMatrix * float4(v.positionSize.xyz, 1.0);
        out.color = v.color;
        return out;
    }

    fragment float4 trailFragment(TrailOut in [[stage_in]]) {
        return float4(acesToneMap(in.color.rgb), in.color.a);
    }

    vertex SphereOut coronaVertex(
        MitraVertexIn in [[stage_in]],
        constant MitraUniforms &u [[buffer(1)]]
    ) {
        SphereOut out;
        float4 worldPos = u.modelMatrix * float4(in.position, 1.0);
        out.position = u.viewProjectionMatrix * worldPos;
        out.worldPos = worldPos.xyz;
        out.worldNormal = float3(0, 0, 1);
        out.localPos = in.position;
        out.uv = in.uv;
        return out;
    }

    fragment float4 coronaFragment(
        SphereOut in [[stage_in]],
        constant MitraUniforms &u [[buffer(1)]]
    ) {
        float2 centered = (in.uv - float2(0.5)) * 2.0;
        float dist = length(centered);
        if (dist > 1.0) discard_fragment();

        float audio = u.paramsA.y;
        float glow = u.paramsA.z;
        float intensity = u.paramsA.w;
        float pulse = u.paramsB.z;

        float fog = exp(-dist*dist*6.0);
        float streak = exp(-abs(centered.y)*140.0) * exp(-abs(centered.x)*3.6);
        float3 col = mix(float3(0.029,0.14,0.34),u.primaryColor.rgb, fog);
        float3 spectral = col * (0.20*fog + 0.027) + streak * float3(0.18,0.55,0.9);
        float amount = (0.58 + 0.30*audio + 0.37*pulse) * glow * intensity;
        return float4(spectral,amount * (1.0-smoothstep(0.62,1.0,dist)));
    }

    // Quarter-resolution bright pass, followed by a separable Gaussian on the GPU.
    struct PostVertex { float4 position [[position]]; float2 uv; };
    vertex PostVertex postVertex(uint id [[vertex_id]]) {
        float2 uv = float2(id == 1 ? 2.0 : 0.0,id == 2 ? 2.0 : 0.0);
        return { float4(uv*float2(2,-2)+float2(-1,1),0,1), uv };
    }
    fragment half4 highlights(PostVertex in [[stage_in]],texture2d<half> src [[texture(0)]]) {
        constexpr sampler s(filter::linear, address::clamp_to_edge);
        float2 step = 1.0/float2(src.get_width(),src.get_height());
        half3 c = (src.sample(s,in.uv+step).rgb + src.sample(s,in.uv-step).rgb
                 + src.sample(s,in.uv+step*float2(-1,1)).rgb + src.sample(s,in.uv+step*float2(1,-1)).rgb)*0.25h;
        return half4(c*smoothstep(0.42h,0.89h,max(c.g,c.b)),1.0h);
    }
    fragment half4 composite(PostVertex in [[stage_in]],texture2d<half> src [[texture(0)]],
                texture2d<half> blur [[texture(1)]],constant float &amount [[buffer(0)]]) {
        constexpr sampler s(filter::linear, address::clamp_to_edge);
        half4 base = src.sample(s,in.uv);
        half3 light = blur.sample(s,in.uv).rgb * half3(0.42h,0.77h,1.0h) * half(amount);
        return half4(base.rgb + light*(1.0h-base.rgb),max(base.a,max(light.r,max(light.g,light.b))));
    }
    """#
}
