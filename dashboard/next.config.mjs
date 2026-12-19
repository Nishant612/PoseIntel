export default {
  devIndicators: false, output: process.env.CONTAINER_BUILD ? "standalone" : undefined,
  async rewrites() {
    return [
      { source: "/api/:path*", destination: (process.env.CONTAINER_BUILD ? "http://api:3000" : "http://127.0.0.1:3000") + "/v1/:path*" },
    ];
  },
};

